package com.ttsdocreader.mobile.data

import android.content.Context
import org.json.JSONObject
import java.io.ByteArrayOutputStream
import java.io.File
import java.util.UUID
import kotlin.math.abs

data class MobileVoiceProfile(
    val id: String, val name: String, val description: String = "",
    val durationSeconds: Double = 0.0, val source: String = "upload",
    val createdAt: String = "",
)

/**
 * On-device voice profiles (mirrors the backend store): user-supplied sample
 * WAVs under filesDir/voices/<id>/, normalized to 24 kHz mono on ingest.
 * These are the user's own recordings — never synthesized audio.
 */
class VoiceProfileStore(context: Context) {
    private val root = File(context.applicationContext.filesDir, "voices").apply { mkdirs() }

    fun sampleFile(profile: MobileVoiceProfile): File = File(File(root, profile.id), "sample.wav")

    fun list(): List<MobileVoiceProfile> =
        root.listFiles()?.filter { it.isDirectory }?.mapNotNull { dir ->
            runCatching {
                val o = JSONObject(File(dir, "profile.json").readText())
                MobileVoiceProfile(o.optString("id", dir.name), o.optString("name"), o.optString("description"),
                    o.optDouble("duration"), o.optString("source", "upload"), o.optString("createdAt"))
            }.getOrNull()
        }?.sortedByDescending { it.createdAt } ?: emptyList()

    fun create(name: String, description: String, wavBytes: ByteArray, source: String = "upload"): MobileVoiceProfile {
        require(name.isNotBlank()) { "Give the voice profile a name." }
        val (normalized, duration) = normalizeWav(wavBytes)
        val id = UUID.randomUUID().toString().replace("-", "")
        val folder = File(root, id).apply { mkdirs() }
        File(folder, "sample.wav").writeBytes(normalized)
        val profile = MobileVoiceProfile(id, name.trim(), description.trim(), duration, source,
            java.time.Instant.now().toString())
        JSONObject().apply {
            put("id", id); put("name", profile.name); put("description", profile.description)
            put("duration", duration); put("source", source); put("createdAt", profile.createdAt)
        }.let { File(folder, "profile.json").writeText(it.toString()) }
        return profile
    }

    fun delete(id: String) {
        require(Regex("[0-9a-f]{32}").matches(id)) { "Invalid voice profile id." }
        File(root, id).deleteRecursively()
    }

    companion object {
        const val MIN_SECONDS = 3.0
        const val MAX_SECONDS = 30.0
        const val SAMPLE_RATE = 24000

        /** Parse PCM WAV -> mono 24 kHz PCM16 WAV bytes + duration seconds. */
        fun normalizeWav(data: ByteArray): Pair<ByteArray, Double> {
            require(data.size >= 44 && data.decodeAscii(0, 4) == "RIFF" && data.decodeAscii(8, 12) == "WAVE") {
                "Sample must be a WAV file (.wav)."
            }
            fun u16(off: Int) = (data[off].toInt() and 0xFF) or ((data[off + 1].toInt() and 0xFF) shl 8)
            fun u32(off: Int) = (data[off].toInt() and 0xFF).toLong() or
                ((data[off + 1].toInt() and 0xFF).toLong() shl 8) or
                ((data[off + 2].toInt() and 0xFF).toLong() shl 16) or
                ((data[off + 3].toInt() and 0xFF).toLong() shl 24)
            var channels = 1; var rate = 0; var bits = 16; var dataOff = -1; var dataLen = 0
            var off = 12
            while (off + 8 <= data.size) {
                val id = data.decodeAscii(off, off + 4); val size = u32(off + 4).toInt()
                when (id) {
                    "fmt " -> { channels = u16(off + 10); rate = u32(off + 12).toInt(); bits = u16(off + 22) }
                    "data" -> { dataOff = off + 8; dataLen = minOf(size, data.size - dataOff) }
                }
                off += 8 + size + (size % 2)
                if (dataOff >= 0 && rate > 0) break
            }
            require(rate > 0 && dataOff >= 0) { "Could not read WAV sample." }
            require(bits == 8 || bits == 16 || bits == 32) { "Unsupported WAV bit depth." }
            val bytesPerSample = bits / 8
            val frames = dataLen / (bytesPerSample * channels)
            val duration = frames.toDouble() / rate
            require(duration >= MIN_SECONDS) { "Sample too short (${"%.1f".format(duration)}s). Record at least 3 seconds." }
            require(duration <= MAX_SECONDS) { "Sample too long (${"%.1f".format(duration)}s). Keep it under 30 seconds." }
            val mono = FloatArray(frames)
            for (i in 0 until frames) {
                var sum = 0f
                for (c in 0 until channels) {
                    val p = dataOff + (i * channels + c) * bytesPerSample
                    val v = when (bits) {
                        8 -> ((data[p].toInt() and 0xFF) - 128) / 128f
                        16 -> ((data[p].toInt() and 0xFF) or ((data[p + 1].toInt() and 0xFF) shl 8)).toShort() / 32768f
                        else -> u32(p).toInt() / 2147483648f
                    }
                    sum += v
                }
                mono[i] = sum / channels
            }
            val peak = mono.maxOfOrNull { abs(it) } ?: 0f
            require(peak >= 1e-4f) { "Sample appears silent — record speech at a normal volume." }
            val gain = if (peak > 0.99f) 0.99f / peak else 1f
            val outFrames = maxOf(1, (frames.toDouble() * SAMPLE_RATE / rate).toInt())
            val out = ByteArrayOutputStream()
            val header = ByteArray(44)
            fun putAscii(off: Int, s: String) { for (i in s.indices) header[off + i] = s[i].code.toByte() }
            fun put16(off: Int, v: Int) { header[off] = (v and 0xFF).toByte(); header[off + 1] = ((v shr 8) and 0xFF).toByte() }
            fun put32(off: Int, v: Int) { for (i in 0..3) header[off + i] = ((v shr (8 * i)) and 0xFF).toByte() }
            putAscii(0, "RIFF"); put32(4, 36 + outFrames * 2); putAscii(8, "WAVE"); putAscii(12, "fmt ")
            put32(16, 16); put16(20, 1); put16(22, 1); put32(24, SAMPLE_RATE); put32(28, SAMPLE_RATE * 2)
            put16(32, 2); put16(34, 16); putAscii(36, "data"); put32(40, outFrames * 2)
            out.write(header)
            val ratio = rate.toDouble() / SAMPLE_RATE
            val buf = ByteArray(2)
            for (i in 0 until outFrames) {
                val pos = i * ratio
                val i0 = pos.toInt().coerceAtMost(frames - 1)
                val i1 = minOf(frames - 1, i0 + 1)
                val frac = (pos - i0).toFloat()
                val v = ((mono[i0] * (1 - frac) + mono[i1] * frac) * gain * 32767f)
                    .toInt().coerceIn(-32768, 32767)
                buf[0] = (v and 0xFF).toByte(); buf[1] = ((v shr 8) and 0xFF).toByte()
                out.write(buf)
            }
            return out.toByteArray() to duration
        }

        private fun ByteArray.decodeAscii(from: Int, to: Int): String =
            String(copyOfRange(from, to), Charsets.US_ASCII)
    }
}
