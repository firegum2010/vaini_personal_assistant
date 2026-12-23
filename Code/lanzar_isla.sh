#!/bin/sh
cd "/home/firegum/Documentos/Code/Vaini/vaini_personal_assistant/Code" || exit 1
export VAINI_CARPETA="/home/firegum/Documentos/Code/Vaini/vaini_personal_assistant/Code"
echo "--- $(date) ---" >> "/home/firegum/Documentos/Code/Vaini/vaini_personal_assistant/Code/vaini.log"
exec "/home/firegum/Documentos/Code/Vaini/vaini_personal_assistant/Code/.venv/bin/python" -u "/home/firegum/Documentos/Code/Vaini/vaini_personal_assistant/Code/isla.py" >> "/home/firegum/Documentos/Code/Vaini/vaini_personal_assistant/Code/vaini.log" 2>&1
