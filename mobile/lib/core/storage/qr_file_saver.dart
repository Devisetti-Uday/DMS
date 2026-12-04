import 'package:flutter/services.dart';

/// Saves generated Organization QR PNG bytes to the device Downloads folder on Android.
class QrFileSaver {
  static const _channel = MethodChannel('com.dms.app/files');

  static Future<String> savePngToDownloads({
    required Uint8List bytes,
    required String fileName,
  }) async {
    final location = await _channel.invokeMethod<String>('savePngToDownloads', {
      'bytes': bytes,
      'fileName': fileName,
    });
    return location ?? 'Downloads/$fileName';
  }
}
