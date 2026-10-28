import { Config } from '@remotion/cli/config';

// 渲染质量与兼容性：h264 + yuv420p 保证任意播放器/平台都能吃
Config.setVideoImageFormat('jpeg');
Config.setPixelFormat('yuv420p');
Config.setCodec('h264');
Config.setCrf(18);
// 国内网络下首次渲染会自动下载 headless chrome，超时给足
Config.setBrowserExecutable(null);
