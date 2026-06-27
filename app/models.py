from flask_login import UserMixin
from bson.objectid import ObjectId
from flask import current_app

class User(UserMixin):
    def __init__(self,user_data):
        self.id = str(user_data["_id"])
        self.username = user_data["username"]
        self.role = user_data["role"]

    @staticmethod
    def get(user_id):
        user_data = current_app.db.users.find_one({"_id":ObjectId(user_id)})
        if user_data:
            return User(user_data)
        return None       