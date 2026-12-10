# Simple Live 投屏版（自动构建）

给 [dart_simple_live](https://github.com/xiaoyaocz/dart_simple_live)（Simple Live 1.12.7）加 **DLNA 双向投屏**，用 GitHub Actions 直接构建可安装的 IPA，不需要本地 Mac。

- 产物：每次构建出现在 **Releases** 页，文件 `SimpleLive-Cast.ipa`（无签名）
- 同时附 `analyze.log` / `build.log` / `cast.patch`，方便排查与复现

## 功能

**发送端（手机 → 电视）**

- 直播间底部栏投屏按钮（竖屏 + 全屏），SSDP 搜局域网内电视 / 盒子 / 投影
- 带鉴权的直播源（斗鱼 / 虎牙 / B 站 / 抖音）由手机起局域网中继转发
- **HTTP-FLV 实时 remux 成 MPEG-TS**（H.264 + AAC，不转码），电视基本都能播
- HLS 源：TS 分片拼成连续流；fMP4 分片走播放列表代理 + URI 改写（加密 HLS 也能放）
- 电视音量滑杆、停止投屏、切换设备

**接收端（电脑 / 别的手机 → 这台手机）**

- `我的 → 接收投屏`：手机变成标准 DLNA MediaRenderer
- SSDP 1900 端口应答 + `NOTIFY ssdp:alive`，设备描述 / SCPD / AVTransport / RenderingControl / ConnectionManager 全实现
- 自带网页遥控页（浏览器打开即可播放 / 暂停 / 调音量）

## 安装

1. 打开 [Releases](../../releases) 下载 `SimpleLive-Cast.ipa`
2. 用你原来的侧载方式安装：TrollStore 直接打开 / SideStore / AltStore / Sideloadly 重签
3. Bundle ID 与原版一致（`com.xycz.simple-live`），可覆盖升级，配置与历史保留
4. iOS 14+ 首次投屏会弹**本地网络**权限，必须允许

## 构建是怎么跑起来的

`.github/workflows/build-ipa.yml`（或根目录 `workflow-template.yml` 的同名副本）：
下载补丁并校验 sha256 → clone 上游 → `git apply` → `flutter pub get` → `flutter analyze` → `flutter build ios --release --no-codesign` → 打包 → 发布 Release。

手动重建：Actions → `build-simple-live-cast` → Run workflow，约 25–40 分钟。

本地 Mac 等价流程：`bash scripts/build-ipa.sh`。

## 补丁内容

```
simple_live_app/lib/services/dlna/
  dlna_device.dart  dlna_http.dart  ssdp_discovery.dart  dlna_control.dart
  flv_ts_muxer.dart cast_http_server.dart  dmr_host.dart  dmr_server.dart
simple_live_app/lib/services/cast_service.dart
simple_live_app/lib/services/cast_receiver_service.dart
simple_live_app/lib/modules/live_room/player/cast_sheet.dart
simple_live_app/lib/modules/cast_receiver/{cast_receiver_page,cast_receiver_controller}.dart
```

22 个文件、约 3670 行，零新增第三方依赖。

## 已验证 / 未验证

- FLV→TS 封装器用过真实虎牙 1080p60 流：ffprobe 认 H.264 + AAC，249 帧，`ffmpeg -f null -` 退出码 0，与 `ffmpeg -c copy` 自己转的 TS 一致
- DLNA 描述文档（describe.xml / 三个 SCPD / SOAP 模板）过 well-formedness 校验
- Dart 侧由本仓库 CI 编译验证
