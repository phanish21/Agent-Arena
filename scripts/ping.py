import os
import threading

from arena.llm import get_llm


def watchdog():
    print("\nTIMEOUT: no reply from the model after 45 seconds", flush=True)
    os._exit(1)  # hard exit, works even when the network call is stuck


timer = threading.Timer(45, watchdog)
timer.daemon = True
timer.start()

llm = get_llm()
print(llm.invoke("Say hi in five words.").content)
timer.cancel()