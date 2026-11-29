from fastapi import FastAPI
from models import ChatInput , ChatOutput
from uuid import uuid4 

app = FastAPI()

@app.get("/")
def get_topic(input : ChatInput):

    thread_id = str(uuid4())
    config = {
        "configurable" : {
            "thread_id" : thread_id
        }
    }