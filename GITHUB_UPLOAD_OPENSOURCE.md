# 开源版上传 GitHub 指南

本文件给出创建/更新仓库时需要填写的信息，以及可直接复制的 Git 命令。**以下命令尚未执行**，请在确认后自行运行。

---

## 1. 仓库信息

| 项目 | 值 |
|---|---|
| Repository name | `quizbank-lite` |
| Visibility | **Public** |
| Description（英文） | `Lightweight offline quiz bank and exam-matching app (Flask + SQLite). Text/DOCX/OCR import, answer-text conflict review, local matching with explicit failure. Fictional sample data only.` |
| Description（中文备选） | `轻量级本地题库与考试匹配应用（Flask + SQLite）。支持文本/DOCX/OCR 导入、按答案文字裁决冲突、离线匹配且匹配失败不猜测。仓库仅含虚构示例数据。` |
| Topics | `flask sqlite ocr quiz python offline rapidocr jinja2` |
| Initialize with README | **不要勾选**（本地已有 `README.md`） |
| Add .gitignore | **不要勾选**（本地已有 `.gitignore`） |
| License | MIT（仓库已含 `LICENSE`） |

> 描述文案里没有课程名、姓名、学号或真实题目，可以直接公开使用。

---

## 2. 许可证

仓库已包含 MIT `LICENSE`（`Copyright (c) 2026 meme-ovo`）。如需更换许可证，替换该文件全文即可。

---

## 3. 上传前检查

在仓库根目录执行：

```bash
# 确认敏感文件会被忽略（应看到规则命中；文件不存在时也正常）
git check-ignore -v data/quiz.db config.json 2>/dev/null || echo "无匹配（开源版本就没有这些文件）"

# 敏感词扫描：应无输出
grep -r -n -E "Users[\\/]|学号|身份证|手机号" . --exclude-dir=.git || echo "CLEAN"

# 确认没有不该提交的文件（应无输出）
git ls-files | grep -E "\.(db|sqlite3?|png|docx|pdf)$|config\.json" || echo "CLEAN"
```

---

## 4. Git 命令

```bash
cd /path/to/antibac-quiz-db-opensource   # 仓库根目录

git init
git checkout -b main

# 若远程已有提交（例如网页端建的 LICENSE），先对齐：
git remote add origin https://github.com/meme-ovo/quizbank-lite.git
git fetch origin main
git reset --soft FETCH_HEAD    # 保留远程 LICENSE，暂存其内容

git add .

# 提交前务必看一眼：列表里不应有 config.json、*.db、venv/、.idea/、*.png
git status

git commit -m "Initial commit: QuizBank Lite (open-source demo)"
git push -u origin main
```

如果本地已有 git 仓库或要换远程地址：

```bash
git remote set-url origin https://github.com/meme-ovo/quizbank-lite.git
```

---

## 5. 用 GitHub CLI 一键创建（可选）

需要已安装 `gh` 并运行过 `gh auth login`。仓库已存在时不要重复 `create`，直接用 `git push` 即可。

```bash
gh repo create quizbank-lite --public --source=. --remote=origin --push \
  --description "Lightweight offline quiz bank and exam-matching app (Flask + SQLite). Text/DOCX/OCR import, answer-text conflict review, local matching with explicit failure. Fictional sample data only."
```

---

## 6. 以后更新

```bash
cd <repo-dir>
git add .
git commit -m "简短说明本次改动"
git push
```

上传后建议在 `README.md` 顶部补上仓库链接与许可证徽章（可选）。

---

## 7. 注意事项

- 开源版界面已移除网页导入题库与 SQLite 数据库下载入口，匹配结果不显示答案出处。
- 仓库只含代码、模板、说明与虚构示例；若以后要把自己的题目放进去，请勿提交。
- Windows 下如出现换行符警告，可先执行 `git config core.autocrlf true` 再 `git add .`。
- 推送属于对外操作：确认 `git status` 输出无误后再执行 `git push`。
