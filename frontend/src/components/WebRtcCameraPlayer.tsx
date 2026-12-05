import { useEffect, useRef, useState } from 'react';

interface WebRtcCameraPlayerProps {
  whepUrl: string;
  fallbackUrl: string;
  alt: string;
  className?: string;
  style?: React.CSSProperties;
  timeoutMs?: number;
  onTransportChange?: (transport: 'webrtc' | 'mjpeg') => void;
}

/**
 * WebRTC-First Kamera-Player (WHEP POST application/sdp -> <video>)
 * mit automatischem MJPEG-<img>-Fallback bei Timeout, Fehler oder fehlendem WebRTC.
 */
export function WebRtcCameraPlayer({
  whepUrl,
  fallbackUrl,
  alt,
  className = '',
  style,
  timeoutMs = 3500,
  onTransportChange,
}: WebRtcCameraPlayerProps) {
  const videoRef = useRef<HTMLVideoElement | null>(null);
  const [useFallback, setUseFallback] = useState(
    () => typeof window === 'undefined' || typeof window.RTCPeerConnection === 'undefined' || !whepUrl
  );

  useEffect(() => {
    if (!whepUrl || typeof window === 'undefined' || typeof window.RTCPeerConnection === 'undefined') {
      setUseFallback(true);
      onTransportChange?.('mjpeg');
      return;
    }

    let cancelled = false;
    const pc = new window.RTCPeerConnection({ iceServers: [] });
    const timer = window.setTimeout(() => {
      if (!cancelled) {
        setUseFallback(true);
        onTransportChange?.('mjpeg');
        pc.close();
      }
    }, timeoutMs);

    pc.addTransceiver('video', { direction: 'recvonly' });
    pc.ontrack = (event) => {
      if (cancelled) return;
      window.clearTimeout(timer);
      const stream = event.streams[0] ?? new MediaStream([event.track]);
      if (videoRef.current) {
        videoRef.current.srcObject = stream;
      }
      setUseFallback(false);
      onTransportChange?.('webrtc');
    };
    pc.onconnectionstatechange = () => {
      if (pc.connectionState === 'failed' || pc.connectionState === 'disconnected' || pc.connectionState === 'closed') {
        if (!cancelled) {
          window.clearTimeout(timer);
          setUseFallback(true);
          onTransportChange?.('mjpeg');
        }
      }
    };

    const startNegotiation = async () => {
      try {
        const offer = await pc.createOffer();
        await pc.setLocalDescription(offer);
        const res = await fetch(whepUrl, {
          method: 'POST',
          headers: { 'Content-Type': 'application/sdp' },
          body: offer.sdp ?? '',
        });
        if (!res.ok) {
          throw new Error(`WHEP HTTP ${res.status}`);
        }
        const answerSdp = await res.text();
        if (cancelled) return;
        await pc.setRemoteDescription({ type: 'answer', sdp: answerSdp });
      } catch {
        if (!cancelled) {
          window.clearTimeout(timer);
          setUseFallback(true);
          onTransportChange?.('mjpeg');
          pc.close();
        }
      }
    };

    void startNegotiation();

    return () => {
      cancelled = true;
      window.clearTimeout(timer);
      pc.close();
    };
  }, [whepUrl, timeoutMs, onTransportChange]);

  if (useFallback) {
    return (
      <img
        src={fallbackUrl}
        alt={alt}
        className={className}
        style={style}
        data-testid="camera-mjpeg-fallback"
      />
    );
  }

  return (
    <video
      ref={videoRef}
      autoPlay
      playsInline
      muted
      aria-label={alt}
      className={className}
      style={style}
      data-testid="camera-webrtc-video"
    />
  );
}
