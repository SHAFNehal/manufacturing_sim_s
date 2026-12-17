"""Double-click launcher and headless browser entry point."""
import multiprocessing
import os
import secrets
import socket
import subprocess
import sys
import threading
import webbrowser


def launch(window=True):
    import uvicorn
    from .webapp import make_app
    from .project import PROJECTS
    PROJECTS.mkdir(parents=True, exist_ok=True)
    token = secrets.token_urlsafe(32)
    sock = socket.socket()
    sock.bind(("127.0.0.1", 0))
    origin = "http://127.0.0.1:" + str(sock.getsockname()[1])
    url = origin + "/#" + token
    server = uvicorn.Server(uvicorn.Config(make_app(token, origin), log_config=None,
                                            access_log=False, ws="none", loop="asyncio"))
    def browser():
        import time
        for _ in range(100):
            if server.started:
                webbrowser.open(url)
                return
            time.sleep(.1)
    threading.Thread(target=browser, daemon=True).start()
    if not window:
        return server.run(sockets=[sock])
    import tkinter as tk
    from tkinter import ttk
    root = tk.Tk()
    root.title("Manufacturing Simulator (Small)")
    ttk.Label(root, text="Local simulator", padding=15).pack()
    def folder():
        if sys.platform == "win32":
            os.startfile(PROJECTS)
        else:
            subprocess.Popen(["open" if sys.platform == "darwin" else "xdg-open", str(PROJECTS)])
    for title, command in (("Open browser", browser), ("Project folder", folder), ("Quit", root.destroy)):
        ttk.Button(root, text=title, command=command).pack(padx=32, pady=6, fill="x")
    thread = threading.Thread(target=server.run, kwargs={"sockets": [sock]}, daemon=True)
    thread.start()
    root.mainloop()
    server.should_exit = True
    thread.join(3)


def main():
    multiprocessing.freeze_support()
    launch()
