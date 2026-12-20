# bagofholding

Inventory supply stock tracker

## INSTALL for PYTEST

conda create -y -n bhenv -c conda-forge pytest
conda activate bhenv

## TEST

cd tests
pytest -s

## COMMAND LINE OPERATIONS

cd cmdline
python inventory.py

## SERVICE OPERATIONS

cd service
python server.py
open the link in a browser
in browser open inventory.html

CTRL+C will stop the server

## JSON DATA FILE

For both methods the local invenvtory_data.json file will be modified.
If inventory_data.json file not present a new file will be created.

The data file is your database.

Both versions use the same field names for each item:

| Field | Meaning |
|---|---|
| `name` | item name as typed |
| `quantity` | how many are in stock |
| `unit` | e.g. ea, boxes, ft |
| `category` | free text, default `general` |
| `location` | free text |
| `low_stock_threshold` | low-stock alert limit (0 for none) |
| `last_updated` | ISO date and time of the last change |

Older files saved by the web page used `threshold` and `lastUpdated`.
Both versions still read those, and save the standard names above.

## CONVERTING OLD DATA FILES

cd cmdline
python convert_data.py --check path/to/inventory_data.json
python convert_data.py path/to/inventory_data.json

--check only reports which files need converting. Without it the file is
rewritten in place with the standard field names; use -o NEWFILE to write a
copy instead. Fields the converter does not know about are kept.
