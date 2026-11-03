import ConnectionState from "../../components/ConnectionState"; // Display streaming status.

export default function LivePage() {
  return (
    <section aria-labelledby="live-title">
      <h1 id="live-title">Live Stream</h1>
      <p>View live video from the Android camera when connected.</p>

      <ConnectionState status="disconnected" />

      <div className="video-placeholder" role="region" aria-label="Camera video area">
        <p>Camera not connected</p>
        <p>The live video will appear here when an authorized session is available.</p>
      </div>
    </section>
  );
}
