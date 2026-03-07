# 依赖组件

本项目包含一个静态编译的 FFmpeg 可执行文件（位于 `ffmpeg/ffmpeg`），用于处理媒体文件合并(m4a于m4s合并为mp4)。该编译下的FFmpeg 遵循 **LGPL v2.1 或更高版本** 开源。
其源代码可以从 [https://ffmpeg.org](https://ffmpeg.org) 获取，我们使用的版本为 8.0.1

## 编译配置

```bash
./configure --enable-static --disable-shared --prefix=/output --disable-x86asm --disable-doc --disable-avdevice --disable-network --disable-indevs --disable-outdevs --enable-small --disable-swresample --disable-swscale --disable-decoders --disable-encoders --disable-parsers --disable-bsfs --disable-protocols --disable-muxers --disable-demuxers --disable-runtime-cpudetect --disable-debug --disable-iconv --enable-protocol=file --enable-demuxer=mov,concat --enable-muxer=mp4,mov。
```

## 许可证

见同目录下的`"COPYING.LGPLv2.1"`文件
