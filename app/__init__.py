from flask import Flask
from pymongo import MongoClient
from flask_login import LoginManager
from config import Config
from app.models import User

app = Flask(__name__, static_folder="../static")
app.secret_key = Config.SECRET_KEY

# MongoDB connection
client = MongoClient(Config.MONGO_URI)
db = client.get_database()
app.db = db

#Flask_login setup
login_manager = LoginManager()
login_manager.login_view = "login"
login_manager.init_app(app)

@login_manager.user_loader
def load_user(user_id):
    return User.get(user_id)


from app import routes

