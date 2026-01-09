import typing
import requests
import datetime
import json
import pathlib

DownloadInfo = typing.TypedDict('DownloadInfo', {'modified': datetime.datetime | None, 'created': datetime.datetime | None})

def main():
   headers = authenticate()
   marketplace = pathlib.Path('marketplace')
   download_entire_marketplace(marketplace, headers)

def download_entire_marketplace(output: pathlib.Path, headers: dict):
   items = output / 'items'
   images = output / 'images'
   content = output / 'content'
   items.mkdir(parents=True, exist_ok=True)
   images.mkdir(parents=True, exist_ok=True)
   content.mkdir(parents=True, exist_ok=True)
   info = output / 'download.json'
   info_data = load_download_info(info)
   def download(order: str, cache_key: str):
      filter = None if info_data[cache_key] is None else f'{order} ge {info_data[cache_key].isoformat()}'
      for batch in search_batches(order, filter,  headers):
         print(f'Found a batch of {batch['count']} items')
         if info_data[cache_key] is None or info_data[cache_key] <= batch['end']:
            for item in get_batch(order, batch['filter'], headers):
               save_item(item, items, images, content)
               info_data[cache_key] = datetime.datetime.fromisoformat(item[order])
               save_download_info(info_data, info)
   print('Searching for new items...')
   download('CreationDate', 'created')
   #print('Searching for updated items...')
   #download('LastModifiedDate', 'modified')

def load_download_info(path: pathlib.Path) -> DownloadInfo:
   if path.exists():
      with open(path, 'r', encoding='utf-8') as file:
         data = json.load(file)
         if data['modified'] is not None:
            data['modified'] = datetime.datetime.fromisoformat(data['modified'])
         if data['created'] is not None:
            data['created'] = datetime.datetime.fromisoformat(data['created'])
         return data
   return {'modified': None, 'created': None}

def save_download_info(data: DownloadInfo, path: pathlib.Path):
   result = {}
   if data['modified'] is None:
      result['modified'] = None
   else:
      result['modified'] = datetime.datetime.isoformat(data['modified'])
   if data['created'] is None:
      result['created'] = None
   else:
      result['created'] = datetime.datetime.isoformat(data['created'])
   with open(path, 'w', encoding='utf-8') as file:
      json.dump(result, file)

def save_item(item: dict, data: pathlib.Path, images: pathlib.Path, content: pathlib.Path):
   print(f'\t{item['Title']['NEUTRAL']}')
   print(f'\t\t{item['Id']}')
   print(f'\t\tcreated {item['CreationDate']}, modified {item['LastModifiedDate']}')
   out_path = data / (item['Id'] + '.json')
   with open(out_path, 'w', encoding='utf-8') as file:
      json.dump(item, file, indent=2)
   for entry in item['Images']:
      img_path = images / entry['Id']
      if not img_path.exists():
         img_data = requests.get(entry['Url'])
         img_data.raise_for_status()
         with open(img_path, 'wb') as file:
            file.write(img_data.content)
   for entry in item['Contents']:
      content_path = content / entry['Id']
      if not content_path.exists():
         content_data = requests.get(entry['Url'])
         if content_data.status_code != 404:
            content_data.raise_for_status()
            with open(content_path, 'wb') as file:
               file.write(content_data.content)

def request(path: str, data: dict, headers: dict = {}) -> dict:
   result = response(path, data, headers)
   result.raise_for_status()
   return result.json()

def response(path: str, data: dict, headers: dict = {}) -> requests.Response:
   minecraft_titleid = '20ca2'
   url = f'https://{minecraft_titleid}.playfabapi.com/{path}'
   return requests.post(url, json=data | {'TitleId': minecraft_titleid}, headers=headers)

def authenticate() -> dict:
   with open('account.json', 'r', encoding='utf-8') as file:
      account_data = json.load(file)
   account = login(account_data['email'], account_data['password'])
   playfab = account['data']['PlayFabId']
   token = account['data']['EntityToken']['EntityToken']
   entity_response = request('Authentication/GetEntityToken', {'Entity': {'Id': playfab, 'Type': 'master_player_account'}}, {'X-EntityToken': token})
   entity_token = entity_response['data']['EntityToken']
   return {'X-EntityToken': entity_token}

def login(email: str, password: str) -> dict:
   data = {
      'Email': email,
      'Password': password,
   }
   attempt1 = response('Client/LoginWithEmailAddress', data)
   if attempt1.status_code == 401:
      result = attempt1.json()
      if result['errorCode'] == 1001:
         request('Client/RegisterPlayFabUser', data | {'RequireBothUsernameAndEmail': False})
         return request('Client/LoginWithEmailAddress', data)
   attempt1.raise_for_status()
   return attempt1.json()

def intersect_filters(filters: list[str]) -> str:
   if len(filters) == 1:
      return filters[0]
   return ' and '.join([f'({x})' for x in filters])

def batch_filter(order: str, start: datetime.datetime | None, end: datetime.datetime) -> str:
   if start is None:
      return f'{order} le {end.isoformat()}'
   return f'{order} gt {start.isoformat()} and {order} le {end.isoformat()}'

# SearchItems can return up to 300 items in one call, and up to 10000 with repeated calls and continuation tokens
# therefore, we need to break up searches into batches of size 10000 or less
# this binary search strategy partitions time into manageable batches
SearchBatch = typing.TypedDict('SearchBatch', {'start': datetime.datetime | None, 'end': datetime.datetime, 'filter': str, 'count': int})
def search_batches(order: str, filter: str | None, headers: dict) -> typing.Iterator[SearchBatch]:
   last_search = request('Catalog/SearchItems', {'Count': 1, 'OrderBy': f'{order} desc'}, headers)
   last_date = datetime.datetime.fromisoformat(last_search['data']['Items'][0][order])
   start_date = None
   end_date = last_date
   while True:
      subfilter = batch_filter(order, start_date, end_date)
      filters: list[str] = [subfilter]
      if filter is not None:
         filters.append(filter)
      final_filter = intersect_filters(filters)
      search = request('Catalog/SearchItems', {'Count': 1, 'Filter': final_filter}, headers)
      amount: int = search['data']['TotalCount']
      if amount > 10000:
         fake_start = datetime.datetime.min.replace(tzinfo=datetime.UTC) if start_date is None else start_date
         end_date = fake_start + (end_date - fake_start) / 2
      elif amount == 0:
         start_date = end_date
         end_date = end_date + (last_date - end_date) / 2
      else:
         yield {'start': start_date, 'end': end_date, 'filter': final_filter, 'count': amount}
         start_date = end_date
         end_date = last_date
      if start_date == end_date:
         return

# if we know a filter matches 10000 items or fewer, we can get all of its items with continuation tokens
# SearchItems doesn't return all properties, so we pull the IDs and make a second call to GetItems
# GetItems can only return 200 items at a time, unlike SearchItems which could return 300
def get_batch(order: str, filter: str, headers: dict) -> typing.Iterable[dict]:
   token: str | None = None
   while True:
      search = request('Catalog/SearchItems', {'Count': 200, 'ContinuationToken': token, 'Filter': filter, 'OrderBy': order}, headers)
      ids = [x['Id'] for x in search['data']['Items']]
      full_get = request('Catalog/GetItems', {'Ids': ids}, headers)
      for item in full_get['data']['Items']:
         yield item
      if 'ContinuationToken' not in search['data']:
         break
      token = search['data']['ContinuationToken']

if __name__ == '__main__':
   main()
