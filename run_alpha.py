"""Start the Structural Alpha (M1) local service against a disposable library.

    VITRIFIT2_DATA_DIR=/path/to/disposable/library python run_alpha.py
"""
import uvicorn

if __name__ == "__main__":
    uvicorn.run("vitrifit2.alpha:app", host="127.0.0.1", port=8000, reload=False)
