# 小程序微信查看额度回归

## 行为测试（无需服务/依赖）

```sh
node --test miniprogram/tests/contact-membership.test.js
```

测试加载真实 Page/Component 和 utils/api.js，只替换微信运行时/网络边界。覆盖额度、隐藏微信、发布必填和单独授权、个人名片预填及换号、语音发布、仅作者可补填旧帖、保存失败和重试，以及旧入口和组队列表标识移除。

TDD 证据：最初 11 项测试在实现前运行，0 通过、11 失败（缺少 loadContact/onUnlockContact/会员页/授权及旧页面注册等）；实现后 11 通过。增补隐私测试复现 API 日志泄露和 GET 失败保留旧微信，修复后 14 项全部通过。

## 实际 WXML/WXSS 转 HTML 渲染

```sh
python miniprogram/tests/render-contact.py
```

需 Python Playwright + Chromium。输出 `/tmp/travel-miniprogram-contact/` 内的 HTML、截图与 report.json；七种状态：未解锁、已解锁、额度不足、联系方式不可用、旧帖作者补填、发布表单、会员页。检查真实模板插值/条件、正文、默认未勾选、核心控件可见和手机宽度无水平溢出。使用明确的 API fixture，不请求线上服务。

**不是微信开发者工具编译、真机或线上联调结果。** 转换器只覆盖本测试所需的 WXML 子集；正式发布仍需开发者工具和真机验收。自动截图成功，当前会话视觉分析工具返回 400，故不声称完成像素人工核验。

## 接口与范围

- GET/POST `/companions/{id}/contact`；GET `/membership`，均通过 utils/api.js。
- 会员额度来自服务端，不写死 3/20/60，不实现价格/支付。
- 新行程必须提供非空 `contact_wechat` 并手动授权 `contact_consent: true`。名片预填仅从已认证的 GET `/auth/me` 获取，不预勾选授权。
- 旧帖补填走 PATCH `/companions/{id}/contact`，成功后重新 GET 联系方式。微信官方 `wx.request` 文档未列出 PATCH；模拟测试不能证明真机支持，验收需确认真机兼容或协商支持的传输方式。
- 已删除 my-buddies 页面及注册/入口；没有虚构“已查看微信列表”API。
- 保留搜索与匹配 JS、攻略、国家/城市选择、国内路线处理和原发布字段。只替换列表组队显示及首页需求人数文案。
