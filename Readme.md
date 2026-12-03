# Where？？？ / 我TM放哪去了

A local-first object memory system for finding misplaced everyday items.  
一个本地优先的物品记忆系统，用来帮人找回那些"刚刚还在这儿"的日常物品。

**Where？？？ records where your stuff was, so you can ask where it went.**

**一个帮你记住东西放哪了的本地记忆层。**

> What if the answer wasn't a smarter AI, just a better memory?  
> 如果答案不是一个更聪明的 AI，而只是一个更好的记忆呢？

## Concept / 核心想法

This project started from a very simple need: people often lose things not because the objects are hidden, but because nobody remembers the last moment they appeared.

这个项目来自一个很简单的需求：很多东西不是“真的丢了”，只是没人记得它最后一次出现在哪里。

This project was inspired by someone close to me who has a remarkable talent for making everyday objects temporarily disappear.

这个项目的灵感来自我身边一个很擅长让日常物品“临时消失”的人。

The idea is to build a small local memory layer for the physical world. It does not need to be a super-intelligent AI assistant. The current prototype records observations manually and can attach a photo; automatic camera monitoring and object recognition are future goals.

这个项目想给现实世界加一层本地记忆。它不一定需要一个特别聪明的大模型。目前的原型需要手动记录，可以附加照片；自动摄像头监测和物体识别是未来的目标。

My cats definitely cannot remember where things are. So maybe a small local system should.

我的几只猫显然记不住东西放哪了（虽然他们真能扒拉出来远古的东西例如不知道什么时候不见的数据线）。所以也许该让一个本地小朋友来记。

## What It Tries to Solve / 想解决什么

Examples of things people often misplace:
常见会被弄丢的东西：

- phone / 手机
- earbuds / 耳机
- fitness band / 手环
- ID card / 身份证
- bank card / 银行卡
- marker / 记号笔
- water bottle / 水杯
- walking stick / 拐杖
- tools / 工具
- keys / 钥匙
- USB drive / U盘

The goal is simple:

**Search for something, and the system shows where it was last recorded.**

目标很简单：

**搜索某个东西，系统会告诉你最后一次记录它的位置。**

## Tiny Example / 一个小例子

```bash
# Optionally import 10 pre-built demo observations into an empty database
python src/demo.py import

# Record where you left something
python src/demo.py add "Apple Pencil" "sofa" 0.78 "near the black backpack"

# Ask where it is (case-insensitive)
python src/demo.py find "apple pencil"
```

Output:

```
  Apple Pencil was probably last seen @ sofa.
  (recorded ..., confidence: 0.78)
  notes: near the black backpack
```

Each observation has a save time (`timestamp`) and may have a separate time when the item was seen (`observed_at`). See `examples/sample_memory.json` for example names, locations and other fields.

## Local-First / 本地优先

This project is designed to run locally first because home camera data is private.

这个项目优先设计成本地运行，因为家庭摄像头数据非常私人。

Core principles:

- no cloud required for core features
- local storage by default
- user-owned object history
- useful even with a small model or no LLM at all

核心原则：

- 核心功能不依赖云端
- 默认本地存储
- 用户拥有自己的物品历史
- 即使用小模型，甚至不用大语言模型，也应该能工作

## Quick Start

You need Python 3.12 or later for the backend and Node.js 22 or later for the web interface. The CLI uses only Python's standard library.

```bash
git clone https://github.com/SuperOoze0309/WThell-I-Put-It.git
cd WThell-I-Put-It

# Optional: import demo data into a new, empty database
python src/demo.py import

# Record where you put something
python src/demo.py add "keys" "entry table" 0.91 "next to the cat treats"

# Ask where you left it
python src/demo.py find "keys"

# See everything you've recorded
python src/demo.py list
```

That's it. The CLI uses Python's standard library and the same local SQLite database as the web interface. Demo data is optional: `import` reads the 10 examples from `examples/sample_memory.json` into an empty database once. It does not overwrite your observations or modify the example file, and it cannot be repeated in the same database after deleting the examples. Without import, a new database starts empty. Older versions of the CLI wrote observations into the example JSON file; if you used one, back up that file and import it into an empty database to migrate those records. The original file remains on disk.

### Web GUI

A local web interface for browsing, searching, and managing object observations.

```bash
# 1. Install backend deps (a virtual environment is recommended)
python -m venv .venv
# Windows PowerShell: .\.venv\Scripts\Activate.ps1
# macOS/Linux: source .venv/bin/activate
cd backend
pip install -r requirements.txt

# 2. Install frontend deps
cd ../frontend
npm ci

# 3. Optional: import demo data into a new, empty SQLite database
cd ..
python src/demo.py import

# 4. Start the backend (terminal 1)
cd backend
uvicorn main:app --reload --host 127.0.0.1 --port 8000

# 5. Start the frontend (terminal 2)
cd ../frontend
npm run dev

# 6. Open http://127.0.0.1:5173 in your browser
```

For local use on a slower device, run `npm run build` once in `frontend`, then use `npm run preview`. The preview serves prebuilt assets. Keep the backend running at `127.0.0.1:8000`, open `http://127.0.0.1:5173` on that same device, and rebuild after updating the code. The GitHub repository hosts the source code. The local URL refers to the device running your browser.

You can also run the built web interface and API from one Python process. With backend dependencies installed, run these commands from the project root and open `http://127.0.0.1:8000`. This mode only needs Node.js to install and build the web assets.

```bash
cd frontend
npm ci
npm run build
cd ../backend
python -m uvicorn local_app:create_local_app --factory --host 127.0.0.1 --port 8000
```

The GUI includes:
- **Dashboard** — recent observations with stats bar
- **Add** — manually record an object, location, optional observation time, notes and a photo
- **Search** — query objects by name
- **Detail view** — inspect, edit or delete an observation, view a lightweight photo preview, or open the full-resolution photo
- **Image recognition** — separate extension points for object detection and OCR; no recognition model is included or enabled by default
- **Settings** — saved placeholders for future camera, confidence and retention features; changing them does not operate a camera, filter observations, or delete old data

Data is stored locally in `backend/memory.db`. The CLI and web interface share it. Keep the database, SQLite sidecar files and photos private. Choose a JPEG, PNG or WebP up to 8 MiB and 20 megapixels, or select **Open camera** in an observation form and take a single photo. Your browser may ask for camera access. Review the photo before saving. A new observation with an empty observed time uses the time you took the photo, which you can edit. The file picker works with or without a camera. The app corrects EXIF orientation and removes source metadata on save. See [privacy](docs/privacy.md) for storage and deletion details.

Set `WHERE_DATA_DIR` to an absolute local directory outside the repository to store `memory.db` and `storage/snapshots/` together there. Set the same value before starting the API and before running CLI commands. The default is still the `backend` directory. A new directory starts with an empty database; any existing data remains at its previous location.

When you add a record with a photo, the app validates the photo before saving the record. If validation fails, you can replace the image and retry from the same form.

Camera adapters can create both in one local request. The endpoint accepts `observation` as a JSON text field and `snapshot` as an image file, and returns the new record with HTTP 201.

```bash
CAPTURE_ID=$(python -c 'import uuid; print(uuid.uuid4())')
curl http://127.0.0.1:8000/api/observations/with-snapshot \
  -H "Idempotency-Key: $CAPTURE_ID" \
  -F 'observation={"object_name":"keys","location_hint":"entry table","camera_id":"entry","observed_at":"2026-12-01T15:30:00-08:00"}' \
  -F 'snapshot=@photo.jpg;type=image/jpeg'
```

Send `observed_at` as an ISO 8601 calendar date and time with an offset. The API stores it in UTC and accepts up to six fractional digits for seconds. Pass `null` to clear it on an update. The timeline uses the save time for sorting. Use `POST /api/observations` for a text-only record and `PUT /api/observations/{id}/snapshot` to attach or replace a photo on an existing record.

Both creation endpoints can also record a `movement` with `start`, `end` and `analyzed_frames`. Each endpoint position contains normalized image coordinates `x` and `y`, plus an optional `zone` name. Legacy records and observations without a movement return `movement: null`.

Both creation endpoints accept `Idempotency-Key`. Generate a random UUID for each new observation and keep it for retries of the same metadata and image bytes. The same key and request return the existing record, even after the service restarts. A key reused with different content returns HTTP 409. Retrying a request for a deleted record returns HTTP 410. The web form keeps the key for retries with the same fields and selected file while the form stays open. After a reload or a change to the form, check the records list for any previous submission before saving again.

### Simulated camera adapter / 模拟摄像头适配器

With the backend running on `127.0.0.1:8000`, run this from the project root. It generates one color-bar image and saves it as an observation. Use an empty `WHERE_DATA_DIR` on the backend if you want to keep test records separate.

```bash
python -m camera_adapter --object-name "simulated object" --location "test desk" --camera-id "simulated-camera"
```

The adapter uses Python's standard library and sends the image to the local backend. It captures once and reuses the same image, UTC observation time and request ID on retries. The defaults are four attempts and a ten-second socket timeout. Use `--url` for a different loopback port and `--attempts`, `--timeout` or `--retry-delay` to tune a test. Success prints the saved record as JSON. Retry messages print to stderr. If all attempts fail, the command exits with an error and gives the request ID. Check the records before starting a new run because a new run creates a new capture.

Future device sources can implement `Source.capture()` in [camera_adapter/sources.py](camera_adapter/sources.py) and use the same uploader.

For scheduled capture, run this from the project root. It takes three simulated frames, five seconds apart, and waits for their uploads. Omit `--count` to keep capturing until you press Ctrl+C.

```bash
python -m camera_adapter --interval 5 --count 3
```

Use `--density 20/s` or `--density 120/min` to set a rate instead. The adapter aims for evenly spaced capture times and skips missed slots when the machine or queue falls behind.

#### Motion analysis demo / 变化检测与逐帧回看

```bash
python -m camera_adapter --motion --density 1/s --detail-density 15/s --count 4 --location "test room" --zones examples/camera_zones.json
```

This checks the simulated scene once per second and samples up to 15 small frames per second into a bounded memory buffer. If successive checks differ, the adapter reviews the intermediate frames to identify the red test marker and locate its start and end in the image. The example maps its start to 书桌 (desk) and its destination to 置物架 (shelf). Search for `simulated red marker` in the web app and open its observation to see both locations, the number of frames analyzed and the final photo. `--count` limits the number of comparison windows after the initial frame.

The detail rate must be at least twice the check rate, and the two rates must fit the 256-frame buffer for one window. A comparison can miss a move that leaves the same image at both ends. Missing frames or an ambiguous marker make a changed window indeterminate, so it produces no observation.

The optional `--zones` file assigns names to rectangles in a fixed camera view. Use the [sample file](examples/camera_zones.json) as a template. Each `bounds` array is `[left, top, right, bottom]` in normalized coordinates. The top-left corner is `(0, 0)` and the bottom-right is `(1, 1)`. Rectangles can touch but their interiors cannot overlap. At a shared edge, the rectangle starting at that edge owns the point. Outside the configured zones, the web app shows a relative position in the camera view. `--location` gives the overall scene name.

平时按低密度均匀检查画面，发现变化后再逐帧回看。使用示例配置，网页会显示红色标记「从书桌到置物架」，详情还有分析帧数和终点照片。区域名由固定机位配置提供。

#### Offline queue / 离线队列

Each scheduled frame or confirmed movement is saved to a local SQLite queue before upload. If the backend is offline, the queue retains the image, timestamp and request ID. The running adapter retries in the background and removes a queue entry after the backend confirms the record. If you stop the adapter, use the same queue and backend URL to resume delivery without capturing new frames.

```bash
python -m camera_adapter --queue-status
python -m camera_adapter --drain
```

The default queue is `backend/storage/camera-queue.sqlite3`, or `storage/camera-queue.sqlite3` inside `WHERE_DATA_DIR`. Set `--queue` to choose a separate file and use the same file for capture and recovery. A queue belongs to one loopback backend URL. Keep the same backend database when restarting it because that database keeps the request IDs used to prevent duplicates.

A full queue pauses new captures. New queues default to 1,000 entries and 64 MiB of queued content. Set `--queue-max-items` and `--queue-max-bytes` when creating a queue to use different limits. Permanently rejected entries stay in the queue. After fixing the cause, use `python -m camera_adapter --drain --retry-failed` to explicitly retry them.

### Run backend tests

From the project root, with the virtual environment active:

```bash
pip install -r backend/requirements-dev.txt
python -m unittest discover -s backend -v
```

The tests use temporary databases and do not change your saved observations.

## MVP Direction / MVP 方向

The first prototype should be small and boring on purpose.

第一版原型应该故意做小、做简单。

Possible MVP:

- one fixed camera
- one desk, shelf, or entrance area
- several tracked objects
- local image snapshots
- object appearance timeline
- simple text search

可能的 MVP：

- 一个固定摄像头
- 一个桌面、储物架或玄关区域
- 少量追踪物品
- 本地图片快照
- 物品出现时间线
- 简单文本搜索

## Roadmap / 路线

See [docs/roadmap.md](docs/roadmap.md) for the full plan. The short summary:

- **Phase 0** (now): Concept, README, CLI demo, web GUI, example data.
- **Phase 1**: Manual local photo input; automatic image detection is still planned.
- **Phase 2**: Object timeline, snapshot capture, polish the web UI.
- **Phase 3**: Multi-camera support, better tracking, manual correction.
- **Phase 4**: Open source polish, installation guide, Tauri/Electron packaging.

## Further Reading

- [docs/confidence.md](docs/confidence.md) — what the confidence score means (and what it definitely doesn't)
- [docs/privacy.md](docs/privacy.md) — local-first privacy design
- [docs/recognition.md](docs/recognition.md) — local OCR and object-recognition adapter contracts
- [CONTRIBUTING.md](CONTRIBUTING.md) — development and contribution guide

## License / 许可证

MIT License. See [LICENSE](LICENSE).

本项目采用 MIT 许可证，详见 [LICENSE](LICENSE)。
