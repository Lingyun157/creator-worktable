import React from 'react';
import {
  AbsoluteFill,
  Easing,
  Img,
  Sequence,
  interpolate,
  spring,
  staticFile,
  useCurrentFrame,
  useVideoConfig,
} from 'remotion';

/**
 * AI 分镜成片组件。
 *
 * 设计原则：**组件是稳定的，创意在 props 里**。
 * 后端只传结构化分镜（图片、字幕、时长、运镜、转场），不传代码，
 * 这样渲染结果永远可控，不会因为模型写出半截 JSX 而整片失败。
 */

export type Motion = 'zoomIn' | 'zoomOut' | 'panLeft' | 'panRight' | 'static';
export type Transition = 'fade' | 'slide' | 'wipe' | 'none';

export type Scene = {
  index: number;
  src: string;
  caption: string;
  title: string;
  durationInFrames: number;
  motion: Motion;
  transition: Transition;
};

export type Theme = {
  background: string;
  accent: string;
  text: string;
};

export type AgentVideoProps = {
  fps: number;
  width: number;
  height: number;
  aspect: string;
  theme: Theme;
  scenes: Scene[];
  totalFrames: number;
};

const FONT_STACK =
  '"PingFang SC", "Microsoft YaHei", "Noto Sans CJK SC", "Source Han Sans SC", "Helvetica Neue", Arial, sans-serif';

/** 转场时长（帧）：太短像闪屏，太长会吃掉镜头时间 */
const TRANSITION_FRAMES = 12;

const Shot: React.FC<{ scene: Scene; theme: Theme; isLast: boolean }> = ({
  scene,
  theme,
  isLast,
}) => {
  const frame = useCurrentFrame();
  const { fps, width, height } = useVideoConfig();
  const duration = Math.max(1, scene.durationInFrames);

  // 0 → 1 的镜头内时间，用于运镜
  const progress = interpolate(frame, [0, duration - 1], [0, 1], {
    extrapolateRight: 'clamp',
    extrapolateLeft: 'clamp',
  });

  // ---- 运镜（Ken Burns）：放大位移都控制在 15% 以内，避免露边 ----
  let scale = 1;
  let translateX = 0;
  let translateY = 0;
  switch (scene.motion) {
    case 'zoomIn':
      scale = interpolate(progress, [0, 1], [1.0, 1.14]);
      break;
    case 'zoomOut':
      scale = interpolate(progress, [0, 1], [1.14, 1.0]);
      break;
    case 'panLeft':
      scale = 1.12;
      translateX = interpolate(progress, [0, 1], [3, -3]);
      break;
    case 'panRight':
      scale = 1.12;
      translateX = interpolate(progress, [0, 1], [-3, 3]);
      break;
    default:
      scale = 1.02;
      break;
  }

  // ---- 转场：只作用于镜头进入阶段；末镜额外做结尾淡出 ----
  const enter = Math.min(TRANSITION_FRAMES, Math.floor(duration / 3));
  let opacity = 1;
  let clipPath = 'inset(0 0 0 0)';
  let slideOffset = 0;
  if (enter > 0) {
    if (scene.transition === 'fade' || scene.transition === 'none') {
      opacity = interpolate(frame, [0, enter], [0, 1], {
        extrapolateRight: 'clamp',
        easing: Easing.out(Easing.quad),
      });
    } else if (scene.transition === 'slide') {
      slideOffset = interpolate(frame, [0, enter], [6, 0], {
        extrapolateRight: 'clamp',
        easing: Easing.out(Easing.cubic),
      });
    } else if (scene.transition === 'wipe') {
      const cut = interpolate(frame, [0, enter], [100, 0], {
        extrapolateRight: 'clamp',
        easing: Easing.out(Easing.cubic),
      });
      clipPath = `inset(0 ${cut}% 0 0)`;
    }
  }
  if (isLast) {
    const tail = Math.min(18, Math.floor(duration / 3));
    const fadeOut = interpolate(frame, [duration - tail, duration - 1], [1, 0], {
      extrapolateLeft: 'clamp',
      extrapolateRight: 'clamp',
    });
    opacity = Math.min(opacity, fadeOut);
  }

  // ---- 字幕与标题入场 ----
  const captionDelay = Math.min(enter + 6, Math.max(0, duration - 20));
  const captionSpring = spring({
    frame: Math.max(0, frame - captionDelay),
    fps,
    config: { damping: 200, mass: 0.6 },
    durationInFrames: 18,
  });
  const hasImage = Boolean(scene.src);

  const captionSize = Math.max(24, Math.min(width * 0.032, 64));
  const titleSize = Math.max(40, Math.min(width * 0.072, 150));

  return (
    <AbsoluteFill
      style={{
        backgroundColor: theme.background,
        opacity,
        clipPath,
        transform: slideOffset ? `translateX(${slideOffset}%)` : undefined,
        fontFamily: FONT_STACK,
      }}
    >
      {/* 画面主体 */}
      <AbsoluteFill style={{ overflow: 'hidden' }}>
        {hasImage ? (
          <Img
            src={staticFile(scene.src)}
            style={{
              width: '100%',
              height: '100%',
              objectFit: 'cover',
              transform: `scale(${scale}) translate(${translateX}%, ${translateY}%)`,
            }}
          />
        ) : (
          <AbsoluteFill
            style={{
              background: `radial-gradient(circle at 30% 25%, ${theme.accent}44 0%, ${theme.background} 62%)`,
            }}
          />
        )}
      </AbsoluteFill>

      {/* 底部渐变压暗，保证字幕可读 */}
      <AbsoluteFill
        style={{
          background: `linear-gradient(to bottom, transparent 40%, ${theme.background}CC 82%, ${theme.background}F2 100%)`,
        }}
      />

      {/* 大标题：只在有 title 的镜头出现，居中偏上 */}
      {scene.title ? (
        <AbsoluteFill
          style={{
            justifyContent: 'flex-start',
            alignItems: 'center',
            paddingTop: height * 0.16,
            opacity: captionSpring,
            transform: `translateY(${(1 - captionSpring) * 24}px)`,
          }}
        >
          <div
            style={{
              color: theme.text,
              fontSize: titleSize,
              fontWeight: 800,
              letterSpacing: '0.04em',
              textAlign: 'center',
              padding: `0 ${width * 0.08}px`,
              textShadow: '0 6px 28px rgba(0,0,0,0.55)',
              lineHeight: 1.2,
            }}
          >
            {scene.title}
          </div>
          <div
            style={{
              width: Math.min(width * 0.12, 160),
              height: 5,
              marginTop: 22,
              borderRadius: 3,
              backgroundColor: theme.accent,
            }}
          />
        </AbsoluteFill>
      ) : null}

      {/* 字幕条 */}
      {scene.caption ? (
        <AbsoluteFill
          style={{
            justifyContent: 'flex-end',
            alignItems: 'center',
            paddingBottom: height * 0.11,
            paddingLeft: width * 0.08,
            paddingRight: width * 0.08,
          }}
        >
          <div
            style={{
              opacity: captionSpring,
              transform: `translateY(${(1 - captionSpring) * 18}px)`,
              color: theme.text,
              fontSize: captionSize,
              fontWeight: 600,
              lineHeight: 1.5,
              textAlign: 'center',
              padding: `${captionSize * 0.45}px ${captionSize * 0.9}px`,
              borderRadius: captionSize * 0.5,
              backgroundColor: 'rgba(0,0,0,0.42)',
              border: `1px solid ${theme.accent}55`,
              backdropFilter: 'blur(6px)',
              boxShadow: '0 8px 32px rgba(0,0,0,0.35)',
            }}
          >
            {scene.caption}
          </div>
        </AbsoluteFill>
      ) : null}
    </AbsoluteFill>
  );
};

/** 全局细进度条，让成片有明确的「播放感」 */
const ProgressBar: React.FC<{ theme: Theme; total: number }> = ({ theme, total }) => {
  const frame = useCurrentFrame();
  const { width } = useVideoConfig();
  const pct = Math.max(0, Math.min(1, total > 0 ? frame / total : 0));
  return (
    <div
      style={{
        position: 'absolute',
        left: 0,
        bottom: 0,
        width: `${pct * 100}%`,
        height: Math.max(3, width * 0.002),
        backgroundColor: theme.accent,
        opacity: 0.9,
      }}
    />
  );
};

export const AgentVideo: React.FC<AgentVideoProps> = ({ scenes, theme, totalFrames }) => {
  const safeTheme: Theme = theme ?? {
    background: '#0B0B0F',
    accent: '#FF5C8A',
    text: '#FFFFFF',
  };
  const list = Array.isArray(scenes) && scenes.length > 0 ? scenes : [];

  // 预先算好每个镜头的起始帧，避免在 map 里累积可变状态
  const offsets: number[] = [];
  let cursor = 0;
  for (const scene of list) {
    offsets.push(cursor);
    cursor += Math.max(1, scene.durationInFrames);
  }

  return (
    <AbsoluteFill style={{ backgroundColor: safeTheme.background }}>
      {list.map((scene, i) => {
        const duration = Math.max(1, scene.durationInFrames);
        return (
          <Sequence key={scene.index ?? i} from={offsets[i]} durationInFrames={duration}>
            <Shot scene={scene} theme={safeTheme} isLast={i === list.length - 1} />
          </Sequence>
        );
      })}
      <ProgressBar theme={safeTheme} total={Math.max(1, totalFrames || cursor)} />
    </AbsoluteFill>
  );
};
