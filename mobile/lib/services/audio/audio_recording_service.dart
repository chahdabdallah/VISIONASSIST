import 'dart:io';

import 'package:path_provider/path_provider.dart';
import 'package:permission_handler/permission_handler.dart';
import 'package:record/record.dart';
import 'package:uuid/uuid.dart';

class AudioRecordingException implements Exception {
  final String message;
  const AudioRecordingException(this.message);
}

class AudioRecordingService {
  final AudioRecorder _recorder;
  AudioRecordingService({AudioRecorder? recorder})
    : _recorder = recorder ?? AudioRecorder();

  Future<void> start() async {
    final permission = await Permission.microphone.request();
    if (!permission.isGranted) {
      throw const AudioRecordingException(
        'Microphone permission is required to record a question.',
      );
    }
    if (!await _recorder.isEncoderSupported(AudioEncoder.wav)) {
      throw const AudioRecordingException(
        'This device cannot record the required WAV format.',
      );
    }
    final directory = await getTemporaryDirectory();
    final path =
        '${directory.path}/visionassist-question-${const Uuid().v4()}.wav';
    await _recorder.start(
      const RecordConfig(
        encoder: AudioEncoder.wav,
        sampleRate: 16000,
        numChannels: 1,
      ),
      path: path,
    );
  }

  Future<File> stopAndValidate() async {
    final path = await _recorder.stop();
    if (path == null) {
      throw const AudioRecordingException('No recording was created.');
    }
    final file = File(path);
    final bytes = await file.readAsBytes();
    if (bytes.length < 44 ||
        String.fromCharCodes(bytes.take(4)) != 'RIFF' ||
        String.fromCharCodes(bytes.skip(8).take(4)) != 'WAVE') {
      await _delete(file);
      throw const AudioRecordingException(
        'The recording is not a valid WAV file.',
      );
    }
    if (bytes.length <= 44) {
      await _delete(file);
      throw const AudioRecordingException(
        'The recording is empty. Please record your question again.',
      );
    }
    return file;
  }

  Future<void> cancel() async {
    await _recorder.cancel();
  }

  Future<void> dispose() => _recorder.dispose();
  Future<void> delete(File file) => _delete(file);
  Future<void> _delete(File file) async {
    if (await file.exists()) await file.delete();
  }
}
