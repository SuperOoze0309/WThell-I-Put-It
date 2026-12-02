import { useEffect, useRef, useState } from "react";

const MAX_BYTES = 8 * 1024 * 1024;
const CAMERA_WAIT_MS = 20000;
const VIDEO_WAIT_MS = 10000;
const ENCODE_WAIT_MS = 10000;

function stopTracks(stream) {
  stream?.getTracks().forEach((track) => track.stop());
}

function cameraError(error) {
  if (error?.name === "NotAllowedError" || error?.name === "SecurityError") return "Camera access was denied. Allow camera access in your browser if you want to use it.";
  if (error?.name === "NotFoundError" || error?.name === "OverconstrainedError") return "No usable camera was found. Check your camera connection and try again.";
  if (error?.name === "NotReadableError" || error?.name === "AbortError") return "The camera is unavailable or in use by another app. Close the other app and try again.";
  return "Could not start the camera. Check your device and browser settings and try again.";
}

function encodeJpeg(canvas, quality) {
  return new Promise((resolve, reject) => {
    const timer = setTimeout(() => reject(new Error("Photo processing took too long. Please try again.")), ENCODE_WAIT_MS);
    try {
      canvas.toBlob((blob) => {
        clearTimeout(timer);
        if (!blob || blob.type !== "image/jpeg" || !blob.size) reject(new Error("Could not create a JPEG photo."));
        else resolve(blob);
      }, "image/jpeg", quality);
    } catch {
      clearTimeout(timer);
      reject(new Error("Could not create a JPEG photo."));
    }
  });
}

// Mount only after an explicit user action. This component never requests audio.
export default function CameraCapture({ onCapture, onCancel }) {
  const videoRef = useRef(null);
  const streamRef = useRef(null);
  const removeEndedRef = useRef(null);
  const cancelVideoWaitRef = useRef(null);
  const permissionTimerRef = useRef(null);
  const generationRef = useRef(0);
  const [phase, setPhase] = useState("starting");
  const [error, setError] = useState("");

  function stopCurrent() {
    generationRef.current++;
    clearTimeout(permissionTimerRef.current);
    permissionTimerRef.current = null;
    cancelVideoWaitRef.current?.();
    cancelVideoWaitRef.current = null;
    removeEndedRef.current?.();
    removeEndedRef.current = null;
    stopTracks(streamRef.current);
    streamRef.current = null;
    if (videoRef.current) videoRef.current.srcObject = null;
  }

  function waitForVideo(video, generation) {
    return new Promise((resolve, reject) => {
      let done = false;
      const finish = (err) => {
        if (done) return;
        done = true;
        clearTimeout(timer);
        video.removeEventListener("loadeddata", ready);
        video.removeEventListener("playing", ready);
        video.removeEventListener("error", failed);
        if (cancelVideoWaitRef.current === cancel) cancelVideoWaitRef.current = null;
        if (err) reject(err); else resolve();
      };
      const ready = () => {
        if (video.readyState >= 2 && video.videoWidth > 0 && video.videoHeight > 0) finish();
      };
      const failed = () => finish(new Error("Camera video could not be played. Try again or choose an image instead."));
      const cancel = () => finish(new Error("Camera cancelled."));
      const timer = setTimeout(() => finish(new Error("Camera video did not start in time. Try again or choose an image instead.")), VIDEO_WAIT_MS);
      cancelVideoWaitRef.current = cancel;
      video.addEventListener("loadeddata", ready);
      video.addEventListener("playing", ready);
      video.addEventListener("error", failed);
      try {
        const play = video.play();
        if (play?.catch) play.catch(failed);
        ready();
      } catch { failed(); }
      if (generation !== generationRef.current) cancel();
    });
  }

  async function start() {
    stopCurrent();
    const generation = generationRef.current;
    setError("");
    setPhase("starting");
    if (!navigator.mediaDevices?.getUserMedia) {
      setError("Camera access is unavailable here. Open the app on localhost in a supported browser, or choose an image instead.");
      setPhase("error");
      return;
    }
    permissionTimerRef.current = setTimeout(() => {
      if (generation !== generationRef.current) return;
      stopCurrent();
      setError("Camera access did not respond. Check any browser permission prompt, then try again or choose an image.");
      setPhase("error");
    }, CAMERA_WAIT_MS);
    let stream;
    try {
      stream = await navigator.mediaDevices.getUserMedia({
        video: { width: { ideal: 1280 }, height: { ideal: 720 }, frameRate: { ideal: 15 } },
        audio: false,
      });
      if (generation !== generationRef.current) { stopTracks(stream); return; }
      clearTimeout(permissionTimerRef.current);
      permissionTimerRef.current = null;
      streamRef.current = stream;
      const tracks = stream.getVideoTracks();
      if (!tracks.length || tracks.every((track) => track.readyState === "ended")) throw new Error("Camera disconnected.");
      const ended = () => {
        if (generation !== generationRef.current) return;
        stopCurrent();
        setError("The camera disconnected. Check the device and try again.");
        setPhase("error");
      };
      tracks.forEach((track) => track.addEventListener("ended", ended));
      removeEndedRef.current = () => tracks.forEach((track) => track.removeEventListener("ended", ended));
      if (!videoRef.current) { stopCurrent(); return; }
      videoRef.current.srcObject = stream;
      await waitForVideo(videoRef.current, generation);
      if (generation === generationRef.current) setPhase("live");
    } catch (err) {
      if (generation !== generationRef.current) return;
      stopCurrent();
      setError(err?.message?.startsWith("Camera video") ? err.message : err?.message === "Camera disconnected." ? "The camera disconnected. Check the device and try again." : cameraError(err));
      setPhase("error");
    }
  }

  useEffect(() => {
    // Deferring to the next task prevents React Strict Mode's development-only
    // mount/cleanup probe from opening two simultaneous permission requests.
    const startTimer = setTimeout(start, 0);
    return () => { clearTimeout(startTimer); stopCurrent(); };
  }, []);

  async function capture() {
    if (phase !== "live") return;
    const video = videoRef.current;
    if (!video?.videoWidth || !video?.videoHeight) {
      setError("The camera has not supplied a frame yet. Please try again.");
      return;
    }
    const capturedAt = new Date();
    const generation = generationRef.current;
    setPhase("capturing");
    setError("");
    const canvas = document.createElement("canvas");
    try {
      const longEdge = Math.max(video.videoWidth, video.videoHeight);
      const shortEdge = Math.min(video.videoWidth, video.videoHeight);
      const scale = Math.min(1, 1280 / longEdge, 720 / shortEdge);
      canvas.width = Math.max(1, Math.round(video.videoWidth * scale));
      canvas.height = Math.max(1, Math.round(video.videoHeight * scale));
      const context = canvas.getContext("2d");
      if (!context) throw new Error("Photo capture is unavailable in this browser.");
      context.drawImage(video, 0, 0, canvas.width, canvas.height);
      let blob;
      for (const quality of [0.9, 0.75, 0.6, 0.4]) {
        blob = await encodeJpeg(canvas, quality);
        if (generation !== generationRef.current) return;
        if (blob.size <= MAX_BYTES) break;
      }
      if (!blob || blob.size > MAX_BYTES) throw new Error("The photo is too large. Please try again.");
      const file = new File([blob], `where-photo-${Date.now()}.jpg`, { type: "image/jpeg" });
      stopCurrent();
      onCapture(file, capturedAt);
    } catch (err) {
      if (generation !== generationRef.current) return;
      setError(err?.message || "Could not capture a photo. Please try again.");
      setPhase("live");
    } finally {
      canvas.width = 0;
      canvas.height = 0;
    }
  }

  function close() {
    stopCurrent();
    onCancel();
  }

  return <section className="camera-capture" aria-label="Camera">
    <video ref={videoRef} className="camera-preview" autoPlay playsInline muted hidden={phase === "error"} aria-label="Camera preview" />
    {phase === "starting" && <p className="camera-status" role="status">Starting camera. If prompted, allow access in your browser.</p>}
    {phase === "capturing" && <p className="camera-status" role="status">Preparing photo...</p>}
    {error && <p className="camera-error" role="alert">{error}</p>}
    <div className="camera-actions">
      {phase === "error" && <button type="button" className="secondary-button" onClick={start}>Try again</button>}
      <button type="button" className="secondary-button" onClick={capture} disabled={phase !== "live"}>Take photo</button>
      <button type="button" className="secondary-button" onClick={close}>Close camera</button>
    </div>
  </section>;
}
