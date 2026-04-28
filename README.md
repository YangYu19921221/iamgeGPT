# GPT Image Studio

一个零依赖的 OpenAI 兼容图像生成前端,支持 **文生图 / 图生图 / 多图融合**。

## 启动

```bash
python3 server.py
```

启动后会自动用浏览器打开 `http://127.0.0.1:8787/`。

> 必须通过本地服务器访问,**不能直接双击打开 HTML**(浏览器会以 `file://` 拒绝跨域请求)。

## 功能

| Tab | 接口 | 协议 |
|-----|------|------|
| 文生图 | `POST /v1/images/generations` | JSON |
| 图生图 | `POST /v1/images/edits` | multipart, `image=@file` |
| 多图融合 | `POST /v1/images/edits` | multipart, 多次 `image[]=@file` |

## 工作原理

为绕过浏览器 CORS,前端把请求发送到本地 `server.py`,它通过请求头 `X-Target-Base` 转发到你填写的 Base URL(如 `https://pikachu.claudecode.love`)。

## 文件

- `index.html` — 前端 UI(Tailwind via CDN,纯 vanilla JS)
- `server.py` — 本地静态文件 + CORS 代理(Python 3 标准库)

## 自定义端口

```bash
PORT=9000 python3 server.py
```
