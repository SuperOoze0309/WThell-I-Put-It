# Local recognition adapters

Where has separate interfaces for OCR and object recognition. **No model or real adapter is included**, including Xiaomi-OCR-0. Both capabilities are disabled until a developer explicitly registers and selects an adapter. Setting an environment variable alone does not install or load a model. See the [Xiaomi-OCR-0 project](https://github.com/xiaomi-research/Xiaomi-OCR-0) for its own documentation; an adapter and local model runtime still need to be implemented and tested.

Recognition is triggered manually from an observation that has a snapshot. The API passes a copy of that local snapshot's bytes to the selected adapter. Results are temporary suggestions, are not added to the search index, and do not change the observation. The UI currently displays text and object labels, not location boxes. No runtime or model is downloaded by Where.

## Adapter contract

Register a trusted Python callable with `recognition.register_provider(capability, name, callable)`. Names must start with a lowercase letter and contain only lowercase letters, digits, underscores or hyphens (maximum 64 characters). The callable takes one `bytes` argument containing a stored image and returns a dictionary:

```python
# OCR: both full text and text regions are optional.
{"text": "Keys", "regions": [{"text": "Keys", "bbox": None, "confidence": None}]}

# Objects: an empty list is valid; bbox and confidence are optional.
{"detections": [{"label": "keys", "bbox": {"x": 0.1, "y": 0.2, "w": 0.3, "h": 0.4}, "confidence": 0.8}]}
```

Coordinates are normalized to the stored, orientation-corrected image, with the origin at the top left; confidence, if present, is between 0 and 1. Boxes must fit inside the image. OCR is limited to 40,000 characters and 200 regions; objects are limited to 200 detections; the serialized result is limited to 128 KiB. An invalid result produces an error, rather than being saved. If a provider takes longer than 30 seconds, the request times out; its Python thread cannot be forcibly stopped and remains the sole recognition slot until it finishes.

## Try the interface with a fake adapter

This example returns fixed text and **does not perform OCR**. Create `backend/local_demo_adapter.py` (ignored by Git):

```python
from main import app
from recognition import register_provider

def fake_ocr(image: bytes):
    return {"text": "Demo only: no image was recognized", "regions": []}

register_provider("ocr", "demo", fake_ocr)
```

From the `backend` directory, start it with PowerShell:

```powershell
$env:WHERE_OCR_PROVIDER = 'demo'
..\.venv\Scripts\python.exe -m uvicorn local_demo_adapter:app --host 127.0.0.1 --port 8000
```

On macOS/Linux, use `WHERE_OCR_PROVIDER=demo ../.venv/bin/python -m uvicorn local_demo_adapter:app --host 127.0.0.1 --port 8000`. Start the frontend as described in the README, open an observation with a snapshot, and run OCR. For objects use `register_provider("objects", "name", callable)` and `WHERE_OBJECT_PROVIDER` instead. Provider registration is explicit application code; there is no dynamic import from settings or user input.

`GET /api/recognition/capabilities` reports registration/selection status. `POST /api/observations/{id}/recognition/ocr` and `/objects` run the corresponding selected adapter on the observation's snapshot. A registered adapter is not proof that its model files are installed or working. Adapter errors and timeouts are reported to the caller without logging the image or result.

Adapters are **trusted code**, not sandboxed plugins: they may access local files or the network. Review the implementation and model license before enabling one, and use a local runtime if photos must stay on the device. The local API is not authenticated; keep it bound to loopback.
