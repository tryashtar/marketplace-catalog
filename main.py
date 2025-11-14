import requests
import datetime
import json
import pathlib
import bisect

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
      print(f'{amount} batch: {filter}')
      token = None
      while True:
         search = request('Catalog/SearchItems', {'Count': 300, 'ContinuationToken': token, 'Filter': filter, 'OrderBy': 'CreationDate'}, headers)
         for item in search['data']['Items']:
            yield item
         if 'ContinuationToken' not in search['data']:
            break
         token = search['data']['ContinuationToken']

def authenticate() -> dict:
   with open('account.json', 'r', encoding='utf-8') as file:
      account_data = json.load(file)
   account = login(account_data['email'], account_data['password'])
   playfab = account['data']['PlayFabId']
   token = account['data']['EntityToken']['EntityToken']
   entity_response = request('Authentication/GetEntityToken', {'Entity': {'Id': playfab, 'Type': 'master_player_account'}}, {'X-EntityToken': token})
   entity_token = entity_response['data']['EntityToken']
   return {'X-EntityToken': entity_token}

def download_entire_marketplace(headers: dict, output: pathlib.Path):
   data = output / 'data'
   images = output / 'images'
   output.mkdir(parents=True, exist_ok=True)
   images.mkdir(parents=True, exist_ok=True)
   for item in search(headers):
      out_path = data / (item['Id'] + '.json')
      #with open(out_path, 'w', encoding='utf-8') as file:
      #   json.dump(item, file, indent=2)
      for entry in item['Images']:
         img_path = images / entry['Id']

         if img_path.exists(): continue

         img_data = requests.get(entry['Url'])
         img_data.raise_for_status()
         with open(img_path, 'wb') as file:
            file.write(img_data.content)

def print_most_rated(database: pathlib.Path):
   ratings: list[tuple[int, int | None, str, str | None]] = []
   for path in database.iterdir():
      with open(path, 'r', encoding='utf-8') as file:
         data = json.load(file)
      if 'Rating' in data:
         if 'Price' in data and len(data['Price']['Prices']) > 0:
            price = data['Price']['Prices'][0]['Amounts'][0]['Amount']
         else:
            price = None
         if price is None or price == 0:
            continue
         insert = (data['Rating']['TotalCount'], price, data['Title']['NEUTRAL'], data['DisplayProperties'].get('creatorName'))
         bisect.insort(ratings, insert, key=lambda x: -x[0])
   for i, (rating, price, name, creator) in enumerate(ratings):
      print(f'{i + 1}. "{name}" by {creator} ({rating} ratings) ({price} minecoins)')
      if i >= 100:
         break

def print_most_rated_character_creator(database: pathlib.Path):
   ratings: list[tuple[int, int | None, str, str | None]] = []
   for path in database.iterdir():
      with open(path, 'r', encoding='utf-8') as file:
         data = json.load(file)
      if 'ContentType' not in data or 'Persona' not in data['ContentType']:
         continue
      if 'Rating' in data:
         if 'Price' in data and len(data['Price']['Prices']) > 0:
            price = data['Price']['Prices'][0]['Amounts'][0]['Amount']
         else:
            price = None
         if price is None or price == 0:
            continue
         insert = (data['Rating']['TotalCount'], price, data['Title']['NEUTRAL'], data['DisplayProperties'].get('creatorName'))
         bisect.insort(ratings, insert, key=lambda x: -x[0])
   for i, (rating, price, name, creator) in enumerate(ratings):
      print(f'{i + 1}. "{name}" by {creator} ({rating} ratings) ({price} minecoins)')
      if i >= 100:
         break

def print_free_character_creator(database: pathlib.Path):
   for path in database.iterdir():
      with open(path, 'r', encoding='utf-8') as file:
         data = json.load(file)
      if 'ContentType' not in data or data['ContentType'] != 'PersonaDurable':
         continue
      if 'Price' in data and len(data['Price']['Prices']) > 0:
         price = data['Price']['Prices'][0]['Amounts'][0]['Amount']
      else:
         continue
      if price > 0:
         continue
      name = data['Title']['NEUTRAL']
      creator = data['DisplayProperties'].get('creatorName')
      kind = data['DisplayProperties']['pieceType']
      print(path)
      print(f'{kind} - "{name}" by {creator}')

def print_hidden(database: pathlib.Path):
   for path in database.iterdir():
      with open(path, 'r', encoding='utf-8') as file:
         data = json.load(file)
      if 'hidden_offer' not in data['Tags']:
         continue
      name = data['Title']['NEUTRAL']
      creator = data['DisplayProperties'].get('creatorName')
      print(path)
      print(f'"{name}" by {creator}')

def print_most_expensive(database: pathlib.Path):
   prices: list[tuple[int, pathlib.Path]] = []
   for path in database.iterdir():
      with open(path, 'r', encoding='utf-8') as file:
         data = json.load(file)
      if 'Price' in data and len(data['Price']['Prices']) > 0:
         price = data['Price']['Prices'][0]['Amounts'][0]['Amount']
         if price >= 1000000:
            continue
         insert = (price, path)
         bisect.insort(prices, insert, key=lambda x: -x[0])
   for i, (price, path) in enumerate(prices):
      print(i + 1, price, path)
      if i >= 100:
         break

def print_highest_grossing(database: pathlib.Path):
   profits: list[tuple[int, str, str]] = []
   for path in database.iterdir():
      with open(path, 'r', encoding='utf-8') as file:
         data = json.load(file)
      if 'Rating' in data and 'Price' in data:
         ratings = data['Rating']['TotalCount']
         price = data['Price']['Prices'][0]['Amounts'][0]['Amount']
         if price >= 1000000:
            continue
         insert = (ratings * price, data['Title']['NEUTRAL'], data['DisplayProperties'].get('creatorName'))
         bisect.insort(profits, insert, key=lambda x: -x[0])
   for i, (profit, name, creator) in enumerate(profits):
      print(f'{i + 1}. "{name}" by {creator} ({profit} minecoins)')
      if i >= 100:
         break

def print_highest_grossing_creators(database: pathlib.Path):
   profits: dict[str | None, int] = {}
   for path in database.iterdir():
      with open(path, 'r', encoding='utf-8') as file:
         data = json.load(file)
      if 'Rating' in data and 'Price' in data and 'DisplayProperties' in data:
         ratings = data['Rating']['TotalCount']
         price = data['Price']['Prices'][0]['Amounts'][0]['Amount']
         creator = data['DisplayProperties'].get('creatorName')
         if price >= 1000000:
            continue
         if creator not in profits:
            profits[creator] = 0
         profits[creator] += ratings * price
   for i, (creator, profit) in enumerate(sorted(profits.items(), key=lambda x: x[1], reverse=True)):
      print(f'{i + 1}. "{creator}" ({profit} minecoins)')
      if i >= 100:
         break

def print_all_currencies(database: pathlib.Path):
   currencies: set[str] = set()
   for path in database.iterdir():
      with open(path, 'r', encoding='utf-8') as file:
         data = json.load(file)
      if 'Price' in data:
         for price in data['Price']['Prices']:
            for amount in price['Amounts']:
               currency = amount['CurrencyId']
               if currency not in currencies:
                  print(currency)
               currencies.add(currency)

def main():
   print_hidden(pathlib.Path('marketplace/data'))
   return
   headers = authenticate()
   download_entire_marketplace(headers, pathlib.Path('marketplace'))

if __name__ == '__main__':
   main()
