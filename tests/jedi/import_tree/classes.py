blub = 1

class Config2():
    pass


whaat: str | int = ...
class BaseClass():
    mode = Config2()
    if isinstance(whaat, int):
        mode2 = whaat
