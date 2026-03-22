# FotoRenaming

Переименование фотографий по дате/времени съёмки из EXIF.

## Скачать

[Последний релиз (exe для Windows)](https://github.com/Trumonist/fotorenaming/releases/latest)

## Возможности

- Переименование по дате из EXIF (`DateTimeOriginal`)
- Если EXIF нет — дата изменения файла (помечается жёлтым)
- Дубликаты по времени: суффикс `_1`, `_2`, ...
- Форматы: JPG, PNG, HEIC, RAW и другие
- Опция обработки подпапок
- Выбор формата даты (пресеты + свой)
- Предпросмотр перед переименованием
- Откат к исходным именам по логу

## Запуск

### Windows (exe)
Скачать `fotorenaming.exe` из [Releases](https://github.com/Trumonist/fotorenaming/releases) и запустить.

### Python
```bash
python fotorenaming.py
```
