import os, sys, json
import httpx
from gigachat import GigaChat
from gigachat.exceptions import GigaChatException
from gigachat.models import ChatCompletionRequest, ChatMessage
from dotenv import load_dotenv

load_dotenv()
credentials = os.getenv('GIGACHAT_CREDENTIALS')
ca_bundle_file = os.getenv('GIGACHAT_CA_BUNDLE_FILE')
scope = os.getenv('GIGACHAT_SCOPE')
model = os.getenv('GIGACHAT_MODEL')

if not credentials:
    sys.exit('В .env нет credentials')
if not ca_bundle_file:
    sys.exit('В .env нет ca_bundle_file')
if not scope:
    sys.exit('В .env нет scope')
if not model:
    sys.exit('В .env нет model')
    
prompts = [
    {'name': 'Версия 1',
     'text': """Ты - менеджер магазина 'Удобно'(столы, стулья, офисная мебель, диваны, кровати, кухни, доставка, оптовая продажа).
     Тебе поступают заявки клиентов и тебе нужно определить в какой из трех категорий она относится. 
Три категории заявок: 
1. hot
2. cold
3. irrelevant 
Формат вывода строгий: 'категория | причина'"""},

    {'name': 'Версия 2',
     'text': """Ты - помощник отдела продаж, который сортирует заявки в магазине 'Удобно'(столы, стулья, офисная мебель, диваны, кровати, кухни, доставка, оптовая продажа).
Тебе поступают заявки клиентов и тебе нужно определить в какой из трех категорий она относится.
Три категории заявок:
1. hot - горячая заявка. Клиент готов купить, интересуется насчет цены, условий доставки, хочет оформить заказ
2. cold - холодная заявка. Потенциальный клиент, интересуется, присматривается, но к покупке пока не готов, ему нужно подумать. 
3. irrelevant - не по теме. Это не клиент, спам/реклама, также вопросы не по теме(конкурент, спам, ошибся номером, ищет работу, шутки и проверка бота, подколы).
Формат вывода строгий: "категория | причина", вывод в одну строку, категория только одним словом из трех, никаких других слов и переносов.
ПРАВИЛО ДЛЯ ПОГРАНИЧНОГО СЛУЧАЯ (Edge Case):
Если клиент раньше просто интересовался (был cold), но в текущем сообщении пишет "готов подписывать", "давайте счет" или "оформляем" — категория меняется на **hot**. Текущее намерение важнее прошлого. Если же клиент пишет "в целом интересно, но пока не готов", он остается **cold**.
Примеры из других сфер (для понимания логики):
Заявка: "Мы сейчас выбираем между вами и другим подрядчиком. Скажите, а у вас есть SLA по времени реакции?"
Ответ: cold | Клиент сравнивает предложения, уточняет условия, но решения пока нет
Заявка: "Добрый день! Мы молодая компания, хотим предложить вам свои услуги по продвижению в соцсетях. Кому я могу отправить КП?"
Ответ: irrelevant | Предложение о сотрудничестве от другого бизнеса
Заявка: "Я вчера сомневался, но посоветовался с партнерами. Готовы начать. Куда переводить деньги?"
Ответ: hot | Клиент преодолел сомнения и явно готов к оплате (пограничный случай)"""}
]

try:
    with open('leads.json', 'r', encoding='utf-8') as f:
        applications = json.load(f)
        if not isinstance(applications, list):
            sys.exit('Файл не является списком')
except json.JSONDecodeError:
    sys.exit('Файл не является валидным JSON')
    
except FileNotFoundError:
    sys.exit('Файл leads.json не найден')
    
def create_client():
    client=GigaChat(
      credentials=credentials,
      ca_bundle_file=ca_bundle_file,
      scope=scope,
      model=model,
      timeout=60
    )
    return client


def parse_answer(answer):
    parts = answer.split('|', 1)
    category = parts[0].strip().lower()
    categories = ['hot', 'cold', 'irrelevant']

    if answer.strip():
        if category in categories:
            if len(parts) >1:
                note = parts[1].strip()
                if note:
                    return category, note
                else:
                    return'error', 'не указана причина'
            else:
                return'error', 'нет вертикальной черты'
        else:
            return'error', 'слово не из категории'
    else:
        return'error', 'пустая строка'


def classify_application(client, application, prompt):
    try:
        chat=ChatCompletionRequest(
                        messages=[
                            ChatMessage(role='system', content=prompt),
                            ChatMessage(role='user', content=application)
                            ],
                        temperature=0.1)
        response = client.chat.create(chat)
        answer = response.messages[0].content[0].text
        category, reason = parse_answer(answer)
        tokens = response.usage.total_tokens
        return category, reason, tokens
    except GigaChatException as e:
        print('Ошибка:', e)
        return None
    except httpx.RequestError as e:
        print('Ошибка:', e)
        return None

client=create_client()   
finally_result = []
result_tables = []

for number, application in enumerate(applications, start=1):
    result_tables.append({
        'Номер заявки':number,
        'Ожидание':application.get('expected'),
        'Ответы': {}})

with client:
        for prompt in prompts:
            processed_applications = 0
            coincided_applications = 0
            error_applications = 0
            no_answer = 0
            sum_token = 0
            mismatched_applications = []
            
            print(f"=== Версия: {prompt['name']} ===")
            for number, application in enumerate(applications, start=1):
                if not application.get('text'):
                    print(f'Заявка № {number} пропущена: отсутствует поле "text"')
                    finally_result.append({
                        'Версия':prompt['name'],
                        'Статус': 'skipped_no_text',
                        'Номер':number,
                        'Текст':application.get('text'),
                        'Ожидание':application.get('expected'),
                        'Категория':None,
                        'Причина':None,
                        'Токены':0,
                        'Совпадение':False
                                        })
                    continue
                result = classify_application(client, application['text'], prompt['text'])
                if result is None:
                    no_answer += 1
                    print(f'Заявка не обработана, № заявки - {number}')
                    finally_result.append({
                        'Версия':prompt['name'],
                        'Статус': 'no_answer',
                        'Номер':number,
                        'Текст':application.get('text'),
                        'Ожидание':application.get('expected'),
                        'Категория':None,
                        'Причина':None,
                        'Токены':0,
                        'Совпадение':False
                    })
                    continue
                category, reason, tokens = result
                processed_applications += 1
                sum_token += tokens
                if category == 'error':
                    error_applications += 1
                if category == application.get('expected'):
                    coincided_applications += 1
                    match_word = True
                else:
                    mismatched_applications.append((number, application.get('expected'),category))
                    match_word = False
                result_tables[number - 1]['Ответы'][prompt['name']] = category
                print(number, application['text'][:40], f"Ожидание из словаря: {application.get('expected')}, {match_word}, Ответ: {category}")
                
                finally_result.append({
                    'Версия':prompt['name'],
                    'Статус': 'error' if category == 'error' else 'ok',
                    'Номер':number,
                    'Текст':application.get('text'),
                    'Ожидание':application.get('expected'),
                    'Категория':category,
                    'Причина':reason,
                    'Токены':tokens,
                    'Совпадение':match_word
                })
                
            if processed_applications > 0:
                percent = round(coincided_applications / processed_applications * 100)
                print(f'Процент совпадений - {percent}')
            else:
                print('Нет данных для подсчёта')
                            
            if not mismatched_applications:
                print('Несовпадений нет')
            else:
                for i in mismatched_applications:
                    number, expected, category = i
                    print(f'№{number}, ожидалось {expected}, получено {category}')
            print(f'Обработано заявок: {processed_applications}')
            print(f'Совпало {coincided_applications} из {processed_applications}')
            print(f'Число error: {error_applications}')
            print(f'Число без ответов: {no_answer}')
            print(f'Сумма токенов {sum_token}')

for dictionary in result_tables:
    print(dictionary['Номер заявки'], dictionary['Ожидание'], dictionary['Ответы'].get('Версия 1'), dictionary['Ответы'].get('Версия 2'))

if any(item.get('Статус') in ('ok', 'error') for item in finally_result):
    with open('leads_classified.json', 'w', encoding='utf-8') as f:
        json.dump(finally_result, f, ensure_ascii=False, indent=2)
else:
    print('Нет обработанных заявок — leads_classified.json не перезаписан')
       







