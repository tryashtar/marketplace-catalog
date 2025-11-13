import requests
import datetime
import json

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
   path = 'Catalog/SearchItems'
   start_date: datetime.datetime | None = None
   end_date: datetime.datetime | None = None
   while True:
      if start_date is None and end_date is None:
         filter = None
      else:
         filter_list = []
         if start_date is not None:
            filter_list.append(f'CreationDate gt {start_date}')
         if end_date is not None:
            filter_list.append(f'CreationDate lt {end_date}')
         filter = ' and '.join(filter_list)
      search = request(path, {'Count': 1, 'Filter': filter, 'OrderBy': 'CreationDate'}, headers)
      amount: int = search['data']['TotalCount']
      if amount <= 10000:
         yield filter

def search(headers: dict):

   token = None
   while True:
      print('batch')
      search = request(path, {'Count': 300, 'ContinuationToken': token, 'OrderBy': 'CreationDate'}, headers)
      for item in search['data']['Items']:
         yield item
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
   for i,item in enumerate(search(headers)):
      print(i, item['CreationDate'])

if __name__ == '__main__':
   main()
