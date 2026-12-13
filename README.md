# БИСУП · Диаграммы Archi

[`$to-bisup-diagram-archi`](skills/to-bisup-diagram-archi/SKILL.md) собирает редактируемую модель Archi по описанию бизнес-процесса, программ и технических средств. Агент разбирает текст, а Python размещает элементы, создаёт связи и проверяет файл. Для сборки не нужен сервер или плагин.

[Модель Archi](skills/to-bisup-diagram-archi/examples/stock.archimate) · [Описание процесса](skills/to-bisup-diagram-archi/examples/stock.md) · [Отчёт приёмки](skills/to-bisup-diagram-archi/examples/stock.acceptance.json) · [Правила оформления](skills/to-bisup-diagram-archi/references/rules.md)

![Выдача материалов со склада. Шаги процесса, прикладные сервисы, приложения, технологические сервисы, оборудование и сеть](skills/to-bisup-diagram-archi/examples/stock.png)

## Как пользоваться в Codex

Скопируйте папку [to-bisup-diagram-archi](skills/to-bisup-diagram-archi) целиком в `~/.agents/skills/` либо укажите агенту путь к `SKILL.md` из локального клона. Пример запроса для установленного скилла приведён ниже.

> $to-bisup-diagram-archi Собери AS-IS выдачи материалов по приложенному описанию. Сохрани порядок операций, проверь связи и покажи экспорт из Archi. Отдай .archimate и отчёт приёмки.

В описании укажите, кто и в каком порядке выполняет операции, какое ПО используют на каждом шаге и где оно работает. Если часть работы выполняют вручную, отметьте это. Пример перехода от текста к модели есть в [описании](skills/to-bisup-diagram-archi/examples/stock.md) и [промежуточном JSON](skills/to-bisup-diagram-archi/examples/stock.json). Готовить JSON вручную для Codex не нужно.

## Как проверить результат

Профиль задаёт три группы с фиксированными цветами и два ряда сервисов между ними. Шаги читаются слева направо. Реализация идёт пунктиром к пустому треугольнику, обслуживание - сплошной линией к открытой стрелке. Обе связи направлены снизу вверх. Названия, вложенность, типы и направления описаны в [правилах](skills/to-bisup-diagram-archi/references/rules.md).

- `build` создаёт модель и отчёт сборки. С параметром `--archi` рядом появляется PNG. При пересечениях файл получает статус `draft`.
- `check` заново читает XML. С параметром `--source` сверяет его с описанием в JSON.
- `accept` выполняют после визуального осмотра. Команда повторяет экспорт, сравнивает его с просмотренным PNG и проверяет заливки и наконечники. Статус `accepted` возможен только без ошибок, предупреждений и пересечений. Подробности - в [критериях приёмки](skills/to-bisup-diagram-archi/references/qa.md).

### Запуск из PowerShell

Для сборки и структурной проверки нужен Python 3.10+. Для получения PNG укажите путь к Archi. Для приёмки дополнительно нужен Pillow. Пример проверен на Windows с Archi 5.9.0. Запускайте команды из корня репозитория.

```powershell
$skill = "skills/to-bisup-diagram-archi"
$archi = "C:/Program Files/Archi/Archi.exe"
python -X utf8 "$skill/scripts/bisup.py" build "$skill/examples/stock.json" output/stock.archimate --archi "$archi" --strict
python -X utf8 "$skill/scripts/bisup.py" check output/stock.archimate --source "$skill/examples/stock.json" --strict
```

Откройте `output/stock.png`. Проверьте самые длинные подписи, очерёдность этапов, форму и положение стрелок. После осмотра выполните приёмку.

```powershell
python -X utf8 "$skill/scripts/bisup.py" accept output/stock.archimate --source "$skill/examples/stock.json" --archi "$archi" --reviewed-png output/stock.png --report output/stock.acceptance.json
```

В [примере ремонта](skills/to-bisup-diagram-archi/examples/repair.md) несколько систем совместно реализуют сервис. Сборка [этого сценария](skills/to-bisup-diagram-archi/examples/repair.json) оставляет два пересечения. Тест проверяет, что приёмка отклоняет такой результат и все исходные связи сохраняются.

### Проверки при изменении кода

```powershell
$env:ARCHI_EXE = "C:/Program Files/Archi/Archi.exe"
python -X utf8 -m unittest discover -s tests -v
```

Без `ARCHI_EXE` пропускается повторное сохранение в Archi. Без Pillow пропускается проверка эталонного PNG. Профиль рассчитан на одно состояние и один вид в XML формата Archi 5.0.0. Произвольные проекты, архивы с изображениями и дорожные карты в этот профиль не входят.

## Источники кода

Из [JGS Archi Skills, ревизия a11e363](https://github.com/jgsystemsconsulting/jgs-archi-skills/tree/a11e3634c50c407a1abcae0c7f7a75c568bd8024) взяты `compliance_validate.py` и `naming_convention.py` с [лицензией MIT](skills/to-bisup-diagram-archi/scripts/jgs/LICENSE). Они проверяют типы, допустимые сочетания связей и совпадения названий. Для БИСУП задан собственный набор допустимых сочетаний. Это подмножество ArchiMate.

Локальная расстановка, маршрутизация, проверка геометрии и контроль PNG реализованы в этом репозитории. Порядок проверки опирается на [archi-layout](https://github.com/jgsystemsconsulting/jgs-archi-skills/blob/a11e3634c50c407a1abcae0c7f7a75c568bd8024/skills/archi-layout/SKILL.md). Отдельный [JGS Archi Bridge](https://github.com/jgsystemsconsulting/jgs-archi-mcp) можно использовать для диагностики открытой модели. Экспорт выполняет [командная строка Archi](https://github.com/archimatetool/archi/wiki/Archi-Command-Line-Interface).
