import 'package:just_audio/just_audio.dart';

class AudioPlaybackService {
  final AudioPlayer _player;
  AudioPlaybackService({AudioPlayer? player})
    : _player = player ?? AudioPlayer();
  PlayerState get state => _player.playerState;
  Future<void> play(String url, String token) async {
    await _player.setUrl(url, headers: {'Authorization': 'Bearer $token'});
    await _player.play();
  }

  Future<void> stop() => _player.stop();
  Future<void> dispose() => _player.dispose();
}
