from fastapi import FastAPI

app = FastAPI(title="ChemAI API")


@app.get("/")
def root():
    return {"message": "ChemAI API is running"}
