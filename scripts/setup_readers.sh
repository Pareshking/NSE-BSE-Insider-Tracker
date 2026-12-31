#!/usr/bin/env bash
# The packages and models of the scan readers (scripts/scan_readers.py), each in a folder of its own. Fixed versions: the ones tested.
# Run without the job's passwords:  env -i PATH="$PATH" HOME="$HOME" bash scripts/setup_readers.sh
set -u
D="${SCAN_READERS:-$HOME/scan_readers}"; mkdir -p "$D"
OPENOCR=36b196a78beb0964a2714b638598170da871249b
WHEEL="https://huggingface.co/Yesianrohn/OpenOCRv2-CPU/resolve/$OPENOCR/wheels/openocrv2_cpu-0.1.0-py3-none-any.whl#sha256=d704a7a6769da1b8a81127f8312b63c0c1d4239d66d458be56d6afa861a2de6f"
one() {   # name, the packages, the command that fetches its model
  [ -f "$D/$1/ok" ] && return 0
  rm -rf "${D:?}/$1"; python3 -m venv "$D/$1" && "$D/$1/bin/pip" -q --disable-pip-version-check install numpy pymupdf==1.28.2 "$2" && (cd "$D" && eval "$3") >/dev/null 2>&1 && touch "$D/$1/ok" || echo "$1: not set up"
}
one indra "indra-ocr==1.3.1" "$D/indra/bin/python -c 'import indra_ocr; indra_ocr.load(threads=1)'" &
one openocr "openocrv2-cpu[all] @ $WHEEL" "$D/openocr/bin/python -c \"from openocrv2_cpu import OpenOCRv2; OpenOCRv2(kind='ctc', precision='int8', revision='$OPENOCR')\"" &
one ocria "liteparse==2.26.0" "$D/ocria/bin/lit models pull ocria-nano@1.5.2" &
wait
ls "$D"/*/ok 2>/dev/null | wc -l | sed 's/$/ of 3 readers set up/'
