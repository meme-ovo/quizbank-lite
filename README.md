# QuizBank Lite — 本地题库与考试匹配应用

自用、轻量、本地运行的单用户题库应用。按章节整理单选/多选题,支持文本、截图 OCR、`.docx` 导入;答案冲突按文字裁决;考试照片只在**你自己的本地题库**中匹配,匹配失败会明确提示,**不联网找题、不生成答案**。开源版界面不提供网页导入题库与备份导出功能。

> 这是一个通用题库工具。仓库**不含任何真实题目、答案、截图或数据库**,`sample_data/` 里只有虚构示例。

---

## 功能

1. **题库与章节管理**:按章节筛选、搜索、新建/编辑/删除、查看详情。
2. **多来源导入**
   - 文本粘贴(支持 `1、题干 / A. 选项 / 答案:B / 解析:` 格式)
   - 图片 OCR:可上传或 `Ctrl+V` 粘贴截图,先预览再勾选入库
   - `.docx` 解析:兼容多种从网页复制来的排版
3. **去重与冲突裁决**:按「题干 + 选项内容」指纹去重;**按答案文字**判定冲突——选项顺序不同导致字母不同不算冲突,字母相同但文字不同才算真冲突。裁决前不覆盖正式答案。
4. **考试匹配**:粘贴文字或上传/粘贴照片 OCR,显示匹配答案;匹配结果不显示答案出处,低于阈值显示「匹配失败」,候选标「未确认」,不作为答案。

> 开源版不含备份页面;需要备份时手动复制 `data/quiz.db` 到本地其他位置。

---

## 快速开始

### 安装

```bash
# Windows:双击 start.bat,或手动:
python -m venv venv
./venv/Scripts/python.exe -m pip install -r requirements.txt

# macOS / Linux:
bash start.sh
```

核心依赖:Flask、python-docx、Pillow、rapidocr_onnxruntime(轻量中文 OCR)。`requirements-web.txt` 仅为保留的网页检测模块备用,开源版界面未暴露该功能。

> 国内网络若默认源不可用,加 `-i https://pypi.org/simple`。

### 启动

```bash
./venv/Scripts/python.exe app.py
```

浏览器打开 <http://127.0.0.1:5000>。应用只在本地监听,无登录、无云同步。

### 首次使用

1. 到「导入」页粘贴题目或上传截图,在预览页勾选、修正后入库;
2. 到「考试匹配」页粘贴题目文字或上传照片,查看匹配结果;
3. 需要备份时手动复制 `data/quiz.db` 到本地其他位置(开源版无备份页)。

---

## 目录结构

```text
antibac-quiz-db/
  app.py                    Flask 应用与路由
  modules/
    db.py                   SQLite 建表、CRUD、指纹迁移
    normalize.py            文本标准化、答案文字、指纹、BM25
    conflict.py             去重、按文字判冲突、裁决
    match.py                匹配与答案文字生成
    import_text.py          文本导入
    import_docx.py          docx 导入
    import_image_ocr.py     OCR 引擎与文本清洗
    import_ocr_screenshots.py 截图题目解析、水印过滤
    import_web_quiz.py      网页题目检测(可选)
  templates/ static/        Jinja2 模板与前端资源
  scripts/                  批量导入、章节归类、冲突摘要
  tests/                    三个测试脚本(均用独立测试库)
  sample_data/              虚构示例格式参考(不会自动写入题库)
  data/                     本地真实数据目录(默认不入库)
  config.example.json       配置模板
  start.bat / start.sh      一键启动
```

真实数据全部放在 `data/`,由 `.gitignore` 排除:

```gitignore
data/quiz.db
data/*.db
data/uploads/*
config.json
*.db
*.docx
*.png
```

---

## 配置

复制 `config.example.json` 为 `config.json` 后按需修改:

- `match.title_threshold`:匹配相似度阈值(默认 0.62)。**建议用真实题目校准**,宁可显示失败也不要误答。
- `match.top_n`:候选题数量。
- `web.headless` / `user_data_dir`:网页检测浏览器设置。

> `ocr.enabled` 是历史遗留字段,实际 OCR 只要装了 rapidocr 就可用。

---

## 测试

```bash
./venv/Scripts/python.exe tests/smoke_test.py   # 去重、按文字判冲突、匹配核心逻辑
./venv/Scripts/python.exe tests/web_test.py     # 页面路由、导入预览、无备份页
./venv/Scripts/python.exe tests/e2e_test.py     # 示例数据 → 导入 → 冲突 → 裁决 → 匹配
```

三个脚本都使用独立测试数据库,不会碰 `data/quiz.db`。

---

## 隐私与开源注意

- 本仓库只含代码、配置模板、虚构示例和文档;**真实题库、截图、`.docx`、SQLite 数据库、OCR 原图均未提交**。
- 你自己使用时,截图可能含姓名、学号等水印。应用会按 OCR 文本框倾斜度自动过滤斜向水印,但**开源前请人工确认没有遗留个人信息**。
- 私人仓库也不建议提交原始题目和截图;需要版本管理请用本地备份。
- 上传 GitHub 前建议检查:
  ```bash
  git status
  git check-ignore -v data/quiz.db config.json
  ```

---

## 已知边界

- 网页题目检测未做通用适配,需针对具体平台配置选择器并人工确认。
- 水印过滤的几何阈值针对常见斜向平铺水印;换字体/缩放需重调 `normalize.is_skewed_box`。
- 单用户自用设计,无登录、无权限、无并发控制,请勿暴露到公网。
