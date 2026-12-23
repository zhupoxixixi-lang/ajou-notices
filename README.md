# 亚洲大学中文公告 · Ajou Notices

[打开网站](https://zhupoxixixi-lang.github.io/ajou-notices/) · [更新记录](https://github.com/zhupoxixixi-lang/ajou-notices/actions)

面向亚洲大学中国留学生及一般大学院研究生，汇总学校公开公告的中文要点，无需注册或登录。食堂菜单见 [Ajou Menu](https://zhupoxixixi-lang.github.io/ajou-menu/)。

## 主要功能

- **日期倒数**：首屏显示最近一个截止或开始日期，拖动日期尺或点两侧箭头查看后面的日期。
- **中文公告**：收录一般大学院、外国留学生、国际交流处、奖学金、图书馆等 11 个公开来源，提供摘要、资格条件、重要日期和官方原文。
- **搜索与筛选**：多个关键词用空格隔开；可按适用对象、主题、来源和时间筛选。“清除条件”保留当前标签；没有结果时会提示已结束的公告里有几条符合。
- **截止状态与日历**：默认隐藏已结束的公告；报名截止但活动仍在进行时显示活动日期。支持 ICS 日历订阅和单条日历下载。
- **导出与离线**：支持中文 Markdown、JSON 导出，添加到手机主屏幕后可查看已缓存公告；重新打开时会自动检查新公告。
- **外观**：跟随系统、浅色、深色。

## 自动更新

每日韩国时间 **08:17、12:17、18:17** 自动检查，实际执行可能延迟。学校页面和 PDF 附件经公开的 Jina Reader 读取，海报经公开图片服务读取，这些服务收不到翻译密钥。

新增或变化的公告通过[亚洲大学 LLM 平台](https://ajoullm.ajou.ac.kr/)的 `gpt-6.1-sol`（推理档位 `medium`）整理，消耗学校账号的积分。每次更新最多 24 次翻译请求，超出的公告留到下次。每次更新实际扣除的积分记录在 `data/usage.json`，保留 180 天。更换翻译模型不会重译没有变化的公告。来源或翻译失败时保留旧摘要；学校已经删除的公告会一并移除。结束超过 7 天的公告每周重新核对一次，未收录的公告每天一次，其余每次都核对；学校改了标题的公告会立即重新核对。没有收录的公告及原因记录在 `data/filtered.json`，保留 180 天，不显示在网页上。

仅收录公开公告，不包含 Portal、아주Bb 等登录后内容。中文为要点摘要，重要资格、日期和附件要求请以官方原文为准。

## 部署

1. 在仓库 Settings → Secrets and variables → Actions 添加 `TRANSLATE_API_KEY`（学校 LLM 平台 API Gateway 的密钥）。
2. 在 Settings → Pages 把 Source 设为 GitHub Actions。
3. 换模型时在同一页的 Variables 添加 `TRANSLATE_MODEL` 或 `TRANSLATE_REASONING_EFFORT`，不用改代码。
4. 推送到 `main` 或手动运行 “Update notices and deploy”。缺少密钥时仍会发布已有公告，但更新步骤会报错。

## 开发与校验

界面源文件在 `src/`，`build.py` 生成发布目录 `dist/`。

```powershell
python -m venv .venv
.venv/Scripts/python -m pip install -r requirements.txt
node tests.cjs
.venv/Scripts/python -m unittest discover -s tests -p "test_*.py"
.venv/Scripts/python -X utf8 build.py
```

本地更新公告：参考 `.env.example` 写好 `.env`，再运行 `python -X utf8 update.py`，会产生翻译费用。

公告版权归原发布方；第三方许可见 [THIRD_PARTY_NOTICES](src/THIRD_PARTY_NOTICES.md)。
