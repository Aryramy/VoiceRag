"use client";

import { useEffect, useRef } from "react";
import { useRoomContext } from "@livekit/components-react";
import {
  ConnectionState,
  RoomEvent,
  TrackEvent,
  LocalAudioTrack,
  Track,
  LocalTrackPublication,
} from "livekit-client";

interface AudioDeviceResilienceProps {
  onNotice?: (message: string) => void;
}

export function AudioDeviceResilience({ onNotice }: AudioDeviceResilienceProps) {
  const room = useRoomContext();
  const debounceTimerRef = useRef<NodeJS.Timeout | null>(null);
  const isRecoveringRef = useRef<boolean>(false);
  const onNoticeRef = useRef(onNotice);
  onNoticeRef.current = onNotice;

  useEffect(() => {
    if (!room) return;

    // 1. Debounced OS device change listener
    const handleDeviceChange = () => {
      if (debounceTimerRef.current) {
        clearTimeout(debounceTimerRef.current);
      }

      debounceTimerRef.current = setTimeout(async () => {
        if (!room || room.state !== ConnectionState.Connected) {
          return;
        }

        console.info(
          "[AudioDeviceResilience] OS audio device change detected. Safely hot-swapping to system defaults..."
        );
        let switchedOutput = false;
        let switchedInput = false;

        // Safely switch audio output (playback) to default
        try {
          await room.switchActiveDevice("audiooutput", "default");
          switchedOutput = true;
        } catch (outputErr) {
          console.warn("[AudioDeviceResilience] Non-fatal audio output switch notice:", outputErr);
        }

        // Safely switch audio input (microphone) to default
        try {
          await room.switchActiveDevice("audioinput", "default");
          switchedInput = true;
        } catch (inputErr) {
          console.warn("[AudioDeviceResilience] Non-fatal audio input switch notice:", inputErr);
          // Fallback: try re-enabling microphone if switchActiveDevice encountered an issue
          try {
            await room.localParticipant.setMicrophoneEnabled(true);
            switchedInput = true;
          } catch (reEnableErr) {
            console.warn(
              "[AudioDeviceResilience] setMicrophoneEnabled fallback notice:",
              reEnableErr
            );
          }
        }

        if (switchedOutput || switchedInput) {
          onNoticeRef.current?.("Audio device changed — switched to system default");
        }
      }, 350);
    };

    if (typeof window !== "undefined" && navigator?.mediaDevices?.addEventListener) {
      navigator.mediaDevices.addEventListener("devicechange", handleDeviceChange);
    }

    // 2. Local microphone track 'ended' listener (unplugged headset mic)
    const handleMicTrackEnded = async () => {
      if (isRecoveringRef.current) return;
      isRecoveringRef.current = true;
      console.warn(
        "[AudioDeviceResilience] Local microphone track ended (device detached). Gracefully recovering..."
      );

      try {
        let recovered = false;
        try {
          recovered = await room.switchActiveDevice("audioinput", "default");
        } catch (switchErr) {
          console.warn(
            "[AudioDeviceResilience] switchActiveDevice on ended failed, attempting setMicrophoneEnabled:",
            switchErr
          );
        }

        if (!recovered) {
          try {
            await room.localParticipant.setMicrophoneEnabled(true);
            recovered = true;
          } catch (enableErr) {
            console.warn(
              "[AudioDeviceResilience] setMicrophoneEnabled on ended notice:",
              enableErr
            );
          }
        }

        if (recovered) {
          onNoticeRef.current?.("Microphone detached — switched to default mic");
        }
      } finally {
        isRecoveringRef.current = false;
      }
    };

    // Track active cleanups for ended event listeners
    const trackCleanups = new Map<string, () => void>();

    const attachToTrack = (publication: LocalTrackPublication) => {
      const track = publication.track;
      if (!track || track.kind !== Track.Kind.Audio) return;

      const trackSid = publication.trackSid || `${publication.source}-${Date.now()}`;
      if (trackCleanups.has(trackSid)) return;

      const localAudioTrack = track as LocalAudioTrack;

      const onEnded = () => {
        handleMicTrackEnded();
      };

      localAudioTrack.on(TrackEvent.Ended, onEnded);
      const mediaStreamTrack = localAudioTrack.mediaStreamTrack;
      if (mediaStreamTrack) {
        mediaStreamTrack.addEventListener("ended", onEnded, { once: true });
      }

      trackCleanups.set(trackSid, () => {
        localAudioTrack.off(TrackEvent.Ended, onEnded);
        if (mediaStreamTrack) {
          mediaStreamTrack.removeEventListener("ended", onEnded);
        }
      });
    };

    // Attach to any existing local audio publications
    room.localParticipant.audioTrackPublications.forEach((pub) => {
      attachToTrack(pub);
    });

    // Dynamically listen for newly published or unpublished local tracks
    const onLocalTrackPublished = (publication: LocalTrackPublication) => {
      attachToTrack(publication);
    };

    const onLocalTrackUnpublished = (publication: LocalTrackPublication) => {
      const trackSid = publication.trackSid;
      if (trackSid && trackCleanups.has(trackSid)) {
        trackCleanups.get(trackSid)?.();
        trackCleanups.delete(trackSid);
      }
    };

    room.on(RoomEvent.LocalTrackPublished, onLocalTrackPublished);
    room.on(RoomEvent.LocalTrackUnpublished, onLocalTrackUnpublished);

    return () => {
      if (debounceTimerRef.current) {
        clearTimeout(debounceTimerRef.current);
      }
      if (typeof window !== "undefined" && navigator?.mediaDevices?.removeEventListener) {
        navigator.mediaDevices.removeEventListener("devicechange", handleDeviceChange);
      }
      room.off(RoomEvent.LocalTrackPublished, onLocalTrackPublished);
      room.off(RoomEvent.LocalTrackUnpublished, onLocalTrackUnpublished);
      trackCleanups.forEach((cleanup) => cleanup());
      trackCleanups.clear();
    };
  }, [room]);

  return null;
}
