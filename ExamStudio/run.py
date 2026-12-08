import uvicorn
import shutil
import socket
import subprocess
from backend.api import create_app


def ensure_local_models():
    with socket.socket() as connection:
        connection.settimeout(1)
        if connection.connect_ex(('127.0.0.1',11434))==0:
            return
    executable=shutil.which('ollama')
    if executable:
        subprocess.Popen([executable,'serve'],stdin=subprocess.DEVNULL,stdout=subprocess.DEVNULL,
                         stderr=subprocess.DEVNULL,creationflags=getattr(subprocess,'CREATE_NO_WINDOW',0))


if __name__=='__main__':
    ensure_local_models()
    uvicorn.run(create_app(),host='127.0.0.1',port=8520,log_level='info',access_log=False)
