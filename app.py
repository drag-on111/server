from flask import Flask, send_from_directory, render_template
from jinja2 import select_autoescape
app = Flask(__name__)

@app.route("/")
def index():
    return "<h1>Привіт із Flask!</h1>"

@app.route("/info")
def info():
    return "Це інформаційний маршрут Flask.\n/ - головна сторінка\n/info - інформаційна сторінка, Ви зараз тут\n/hello/<name> - привітання за введеним вменем", 200, {
    "Content-Type": "text/plain; charset=utf-8"
    }
    
app.jinja_env.autoescape = select_autoescape (["html", "htm", "xml", "j2"])
@app.route("/hello/<name>")
def hello(name):
    return render_template("hello.html.j2", name=name)

@app.route("/templates/<path:filename>")
def templates(filename):
    return send_from_directory("templates", filename)

if __name__ == "__main__":
    app.run(host='0.0.0.0', debug=True)