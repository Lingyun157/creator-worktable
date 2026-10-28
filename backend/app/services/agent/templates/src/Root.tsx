import React from 'react';
import { Composition } from 'remotion';
import { AgentVideo, AgentVideoProps } from './AgentVideo';

/**
 * 渲染入口。
 *
 * 分镜数据由后端生成后通过 `--props` 传入，这里只声明一个固定 composition，
 * 真正的时长/分辨率由 `calculateMetadata` 按 props 动态决定——这样后端不必
 * 修改工程文件就能渲染不同画幅、不同长度的片子。
 */

const DEFAULT_PROPS: AgentVideoProps = {
  fps: 30,
  width: 1920,
  height: 1080,
  aspect: '16:9',
  theme: { background: '#0B0B0F', accent: '#FF5C8A', text: '#FFFFFF' },
  scenes: [
    {
      index: 1,
      src: '',
      caption: '占位镜头',
      title: '',
      durationInFrames: 90,
      motion: 'zoomIn',
      transition: 'fade',
    },
  ],
  totalFrames: 90,
};

export const RemotionRoot: React.FC = () => {
  return (
    <Composition
      id="AgentVideo"
      component={AgentVideo}
      durationInFrames={DEFAULT_PROPS.totalFrames}
      fps={DEFAULT_PROPS.fps}
      width={DEFAULT_PROPS.width}
      height={DEFAULT_PROPS.height}
      defaultProps={DEFAULT_PROPS}
      calculateMetadata={({ props }) => {
        const typed = props as AgentVideoProps;
        return {
          durationInFrames: Math.max(1, Math.round(typed.totalFrames || 90)),
          fps: Math.max(1, Math.round(typed.fps || 30)),
          width: Math.max(64, Math.round(typed.width || 1920)),
          height: Math.max(64, Math.round(typed.height || 1080)),
        };
      }}
    />
  );
};
