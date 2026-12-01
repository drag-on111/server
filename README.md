# sim_serv

App on Flask and educational HTTP-server 'BaseHTTPRequestHandler'

## Install
1. Clone repository and enter its catalog
```bash
git clone <REPOSITORY_URL>
cd sim_serv
```
2. Create and activate virtual environment
```bash
python -m venv venv
# Windows (PowerShell / CMD):
venv\Scripts\activate
# Linux / macOS:
source venv/bin/activate
```
3. Install dependencies
```bash
pip install -r requirements.txt
```
## Launch
* **Flask**
```bash
python app.py
# or
py app.py
```
By default: 127.0.0.1:5000
* **Educational HTTP-server**
```bash
python simple_server.py
# or
py simple_server.py
```
By default: 127.0.0.1:8000
## Routes
- ***For Flask***
    - '/' - main page
    - '/info' - information about routes
    - '/hello/<name>' - dynamic route that returns parameter `name` to template `templates/hello.html.j2`, supports autoescape HTML-symbols
    - '/templates/<path:filename>' - returns files (image) from `templates` by `send_from_directory`
    - Other routes - 404 Not Found
- ***For educational HTTP-server***
    - '/' - main page
    - '/info' - information page
    - '/test' - test page
    - Other routes - 404 Not Found