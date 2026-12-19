# DoneAudit 发布素材（草稿，未发布）

## X（英文，配 demo 终端截图/录屏）
My AI agent said "all tests pass ✅".
The tests never ran. The file didn't exist. The diff was empty.

So I built DoneAudit: it re-runs the tests, checks the files, checks the
diff — and stamps the claim DONE or LIED.

Open source, zero deps: <repo link>

## 小红书（中文，配 demo 截图，标 AI 辅助）
标题：AI 说「搞定了」，我一查全是假的
正文：让几个 AI 一起干活，最常见的翻车不是代码写错，是它自信地说
「测试全过✅」——其实测试根本没跑、文件没写、代码一行没改。
我做了个小工具 DoneAudit：自动重跑测试、查文件、查改动，
当场判定「真做完 / 撒谎 / 证据不足」。开源免费。
（注：发布时按平台要求标注 AI 生成/辅助内容）

## 30 秒演示脚本
1. 屏幕：AI 回复「Fixed! All tests pass ✅」
2. 终端：doneaudit demo
3. 三个 ❌ 逐行出现，Verdict: LIED（撒谎）定格
4. 一句话：别信 AI 说做完了，让证据说话。
