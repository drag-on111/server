# sim_serv

App on Flask and educational HTTP-server 'BaseHTTPRequestHandler'
Added text fields for registration form:
- Name - text field, required and alert for user
- Email - text field and checking for valid email address, required and alert for user
- Quantity of participants - integer input, if another format - alert for a wrong input format, required and alert for user
- Topic - text field, required and alert for user
### Expected Behavior (via console)
- **Valid input:** returns `303 See Other` with a `Location` redirect URL and saves the submission.
- **Empty or invalid fields:** returns `422` with error messages; the submission text file is not created.
- **Storage error (`500`):** returns `500` with preserved field values, error feedback, and no redirect; the submission text file is also not created.

## Install
1. Clone repository and enter its catalog
```bash
git clone <REPOSITORY_URL>
cd sim_serv
```
2. Create and run container
```bash
docker compose up --build -d
```

## Routes
- ***For Flask***
    - '/' - main page
    - '/info' - information about routes
    - '/hello/<name>' - dynamic route that returns parameter `name` to template `templates/hello.html.j2`, supports autoescape HTML-symbols
    - '/templates/<path:filename>' - returns files (image) from `templates` by `send_from_directory`
     - '/form' - registration page
    - '/result' - appears after submitted registration page
    - Other routes - 404 Not Found
- ***For educational HTTP-server***
    - '/' - main page
    - '/info' - information page
    - '/test' - test page
    - Other routes - 404 Not Found