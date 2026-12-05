import { describe, it, expect, vi, afterEach } from 'vitest';
import { render, screen, waitFor } from '@testing-library/react';
import { WebRtcCameraPlayer } from '../../components/WebRtcCameraPlayer';

describe('WebRtcCameraPlayer', () => {
  const originalRtc = window.RTCPeerConnection;

  afterEach(() => {
    window.RTCPeerConnection = originalRtc;
    vi.restoreAllMocks();
  });

  it('falls back to MJPEG when RTCPeerConnection is unavailable', () => {
    // @ts-expect-error test environment override
    delete window.RTCPeerConnection;

    render(
      <WebRtcCameraPlayer
        whepUrl="/api/v1/printers/1/camera/whep"
        fallbackUrl="/api/v1/printers/1/camera/stream"
        alt="Drucker 1"
      />
    );

    const img = screen.getByTestId('camera-mjpeg-fallback');
    expect(img).toHaveAttribute('src', '/api/v1/printers/1/camera/stream');
  });

  it('falls back to MJPEG cleanly when WHEP HTTP negotiation fails', async () => {
    const closeSpy = vi.fn();
    class MockPeerConnection {
      ontrack: ((e: unknown) => void) | null = null;
      onconnectionstatechange: (() => void) | null = null;
      connectionState = 'new';
      addTransceiver = vi.fn();
      createOffer = vi.fn().mockResolvedValue({ type: 'offer', sdp: 'v=0\r\n' });
      setLocalDescription = vi.fn().mockResolvedValue(undefined);
      setRemoteDescription = vi.fn().mockResolvedValue(undefined);
      close = closeSpy;
    }
    window.RTCPeerConnection = MockPeerConnection as unknown as typeof RTCPeerConnection;
    vi.spyOn(globalThis, 'fetch').mockResolvedValue(new Response('not found', { status: 404 }));

    render(
      <WebRtcCameraPlayer
        whepUrl="/api/v1/printers/1/camera/whep"
        fallbackUrl="/api/v1/printers/1/camera/stream"
        alt="Drucker 1"
      />
    );

    await waitFor(() => {
      expect(screen.getByTestId('camera-mjpeg-fallback')).toBeInTheDocument();
    });
    expect(closeSpy).toHaveBeenCalled();
  });

  it('negotiates WHEP SDP and closes peer connection on unmount', async () => {
    const closeSpy = vi.fn();
    const setRemoteSpy = vi.fn().mockResolvedValue(undefined);
    class MockPeerConnection {
      ontrack: ((e: unknown) => void) | null = null;
      onconnectionstatechange: (() => void) | null = null;
      connectionState = 'connected';
      addTransceiver = vi.fn();
      createOffer = vi.fn().mockResolvedValue({ type: 'offer', sdp: 'v=0\r\noffer' });
      setLocalDescription = vi.fn().mockResolvedValue(undefined);
      setRemoteDescription = setRemoteSpy;
      close = closeSpy;
    }
    window.RTCPeerConnection = MockPeerConnection as unknown as typeof RTCPeerConnection;
    const fetchSpy = vi
      .spyOn(globalThis, 'fetch')
      .mockResolvedValue(new Response('v=0\r\nanswer', { status: 201 }));

    const { unmount } = render(
      <WebRtcCameraPlayer
        whepUrl="/api/v1/printers/1/camera/whep"
        fallbackUrl="/api/v1/printers/1/camera/stream"
        alt="Drucker 1"
      />
    );

    await waitFor(() => {
      expect(fetchSpy).toHaveBeenCalledWith(
        '/api/v1/printers/1/camera/whep',
        expect.objectContaining({ method: 'POST' })
      );
      expect(setRemoteSpy).toHaveBeenCalledWith({ type: 'answer', sdp: 'v=0\r\nanswer' });
    });

    expect(screen.getByTestId('camera-webrtc-video')).toBeInTheDocument();
    unmount();
    expect(closeSpy).toHaveBeenCalled();
  });
});
