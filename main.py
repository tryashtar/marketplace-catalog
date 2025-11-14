import requests
import datetime
import json
import pathlib

def main():
   headers = authenticate()
   marketplace = pathlib.Path('marketplace')
   if not marketplace.exists():
      download_entire_marketplace(headers, marketplace)
   else:
      update_entire_marketplace(headers, marketplace)

def download_entire_marketplace(headers: dict, output: pathlib.Path):
   data = output / 'data'
   images = output / 'images'
   info = output / 'download.json'
   data.mkdir(parents=True, exist_ok=True)
   images.mkdir(parents=True, exist_ok=True)
   item = None
   for item in get_all(headers, None):
      save_item(item, data, images)
   if item is not None:
      with open(info, 'w', encoding='utf-8') as file:
         json.dump({'last_date': item['LastModifiedDate']}, file)

def save_item(item: dict, data: pathlib.Path, images: pathlib.Path):
   out_path = data / (item['Id'] + '.json')
   with open(out_path, 'w', encoding='utf-8') as file:
      json.dump(item, file, indent=2)
   for entry in item['Images']:
      img_path = images / entry['Id']
      img_data = requests.get(entry['Url'])
      img_data.raise_for_status()
      with open(img_path, 'wb') as file:
         file.write(img_data.content)

def update_entire_marketplace(headers: dict, output: pathlib.Path):
   data = output / 'data'
   images = output / 'images'
   info = output / 'download.json'
   with open(info, 'r', encoding='utf-8') as file:
      info_data = json.load(file)
   data.mkdir(parents=True, exist_ok=True)
   images.mkdir(parents=True, exist_ok=True)
   last_date = info_data['last_date']
   item = None
   for item in get_batch(headers, f'LastModifiedDate gt {last_date}', 'LastModifiedDate'):
      title = item['Title']['NEUTRAL']
      time = item['LastModifiedDate']
      print(f'{title} - {time}')
      save_item(item, data, images)
   if item is not None:
      with open(info, 'w', encoding='utf-8') as file:
         json.dump({'last_date': item['LastModifiedDate']}, file)

def response(path: str, data: dict, headers: dict = {}) -> requests.Response:
   minecraft_titleid = '20ca2'
   url = f'https://{minecraft_titleid}.playfabapi.com/{path}'
   return requests.post(url, json=data | {'TitleId': minecraft_titleid}, headers=headers)

def request(path: str, data: dict, headers: dict = {}) -> dict:
   result = response(path, data, headers)
   result.raise_for_status()
   return result.json()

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

def batches(headers: dict):
   last_search = request('Catalog/SearchItems', {'Count': 1, 'OrderBy': 'CreationDate desc'}, headers)
   last_date = datetime.datetime.fromisoformat(last_search['data']['Items'][0]['CreationDate'])
   start_date = None
   end_date = last_date
   while True:
      if start_date is None:
         filter = f'CreationDate le {end_date.isoformat()}'
      else:
         filter = f'CreationDate gt {start_date.isoformat()} and CreationDate le {end_date.isoformat()}'
      search = request('Catalog/SearchItems', {'Count': 1, 'Filter': filter}, headers)
      amount: int = search['data']['TotalCount']
      if amount > 10000:
         fake_start = datetime.datetime.min.replace(tzinfo=datetime.UTC) if start_date is None else start_date
         end_date = fake_start + (end_date - fake_start) / 2
      elif amount == 0:
         start_date = end_date
         end_date = end_date + (last_date - end_date) / 2
      else:
         yield (filter, amount)
         start_date = end_date
         end_date = last_date
      if start_date == end_date:
         return

def get_all(headers: dict, filter: str | None):
   filters = batches(headers)
   for (subfilter, amount) in filters:
      print(f'{amount} batch: {subfilter}')
      use_filter = subfilter if filter is None else f'({subfilter}) and {filter}'
      for item in get_batch(headers, use_filter, 'CreationDate'):
         yield item

def get_batch(headers: dict, filter: str, order: str):
   token: str | None = None
   while True:
      search = request('Catalog/SearchItems', {'Count': 300, 'ContinuationToken': token, 'Filter': filter, 'OrderBy': order}, headers)
      for item in search['data']['Items']:
         yield item
      if 'ContinuationToken' not in search['data']:
         break
      token = search['data']['ContinuationToken']

if __name__ == '__main__':
   main()
