# sim_serv

Educational project. Serves only for educational purposes.
**What's new?**
- Added Docker Compose
- Integraated Nginx
- Setted main page as navigation

## Install
1. Clone repository and enter its catalog
```bash
git clone <REPOSITORY_URL>
cd sim_serv
```
2. Create folder "data" inside "sim_serv" if it didn't showed up and .env
3. Create and run container
```bash
docker compose up --build -d
```
4. Verification 
```bash
docker compose ps
```
5. Confirm persistence after recreating containers:
```bash
docker compose down && docker compose up -d
```

## Routes
Any information in this repository is fective and doesn't represent any real naccessary data
(DB app.sqlite3 - also for educational purposes)
  - '/' - main page
  - '/info' - information about routes
  - '/hello/<name>' - dynamic route that returns parameter `name` to template `templates/hello.html.j2`, supports autoescape HTML-symbols
  - '/templates/<path:filename>' - returns files (image) from `templates` by `send_from_directory`
  - '/form' - registration page
  - '/result' - appears after submitted registration page
  - '/records' - all grades for students from DB
  - '/records/subjects' - list of subjects and navigate on click to corresponding score rankings
  - '/records/subjects/edit' - form for editing/deleting grades
  - '/records/subjects/add' - form for add grades
  - '/records/subjects/average' - average grades by subject
  - '/records/subjects/ects' - quatity of grades by ECTS for each course
  - '/records/students/ects-by-semester' - quatity of grades by ECTS for each student and semestr
  - '/login' - page for login (you can add user by launching addUser.py)
  - Other routes - 404 Not Found