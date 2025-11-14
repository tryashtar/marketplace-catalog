import requests
import datetime
import json
import pathlib

def request(path: str, data: dict, headers: dict = {}) -> dict:
   result = response(path, data, headers)
   result.raise_for_status()
   return result.json()

def response(path: str, data: dict, headers: dict = {}) -> requests.Response:
   minecraft_titleid = '20ca2'
   url = f'https://{minecraft_titleid}.playfabapi.com/{path}'
   return requests.post(url, json=data | {'TitleId': minecraft_titleid}, headers=headers)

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

def subfilters(headers: dict):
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

def search(headers: dict):
   filters = subfilters(headers)
   for (filter, amount) in filters:
      print(f'batch from {filter} with {amount} items')
      token = None
      while True:
         search = request('Catalog/SearchItems', {'Count': 300, 'ContinuationToken': token, 'Filter': filter, 'OrderBy': 'CreationDate'}, headers)
         for item in search['data']['Items']:
            yield item
         if 'ContinuationToken' not in search['data']:
            break
         token = search['data']['ContinuationToken']

def main():
   with open('account.json', 'r', encoding='utf-8') as file:
      account_data = json.load(file)
   account = login(account_data['email'], account_data['password'])
   playfab = account['data']['PlayFabId']
   token = account['data']['EntityToken']['EntityToken']
   entity_response = request('Authentication/GetEntityToken', {'Entity': {'Id': playfab, 'Type': 'master_player_account'}}, {'X-EntityToken': token})
   entity_token = entity_response['data']['EntityToken']
   headers = {'X-EntityToken': entity_token}
   output = pathlib.Path('marketplace')
   images = output / 'images'
   output.mkdir(parents=True, exist_ok=True)
   images.mkdir(parents=True, exist_ok=True)
   for item in search(headers):
      out_path = output / (item['Id'] + '.json')
      if not out_path.exists():
         with open(out_path, 'w', encoding='utf-8') as file:
            json.dump(item, file, indent=2)
      for entry in item['Images']:
         img_path = images / entry['Id']
         if not img_path.exists():
            img_data = requests.get(entry['Url'])
            img_data.raise_for_status()
            with open(img_path, 'wb') as file:
               file.write(img_data.content)

if __name__ == '__main__':
   main()
