#!/bin/zsh
cd -- "${0:A:h}" || exit 1
python3 aldana.py
if [[ $? -ne 0 ]]; then
  echo 'Revisa LEEME.md: se necesitan Python, tkinter y openpyxl.'
  read '?Pulsa Enter para cerrar.'
fi
