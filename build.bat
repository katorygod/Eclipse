@echo off
python -m pip install --upgrade pyinstaller
pyinstaller --noconfirm --clean Eclipse.spec
