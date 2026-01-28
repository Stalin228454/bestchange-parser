pw_interactive_enrich.py - парсер 
result_final_all_contacts_pw403_deep.json - Входной файл для парсера
result_final_all_contacts_pw403_interactive.json - Содержит все обменники + максимально добранные контакты + служебные поля
export_contacts_readable.py - Экспортирует итоговую базу в  форматы CSV TXT JSON

export/ - Готовые файлы для просмотра и использования

Установка

pip install playwright beautifulsoup4 lxml
python -m playwright install chromium

Запуск парсера

python pw_interactive_enrich.py


Экспорт результатов

python export_contacts_readable.py

Подсчёт статистики (пример)

python -c "import json; d=json.load(open('export/exchangers_contacts_min.json',encoding='utf-8')); print('Всего:',len(d)); print('Без email:',sum(1 for r in d if not r.get('emails'))); print('Без tg:',sum(1 for r in d if not r.get('telegrams')))"
