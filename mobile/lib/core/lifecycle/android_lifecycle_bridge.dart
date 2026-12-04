import 'package:flutter/services.dart';

/// Native Android MethodChannel bridge to detect Recent Apps swipe-away via Service.onTaskRemoved.
class AndroidLifecycleBridge {
  static const _channel = MethodChannel('com.dms.app/lifecycle');

  static Future<void> setSessionActive(bool active) async {
    try {
      await _channel.invokeMethod('setSessionActive', {'active': active});
    } catch (_) {
      // Ignore on non-Android/test environments
    }
  }

  static Future<bool> consumeRequiresReauth() async {
    try {
      final result = await _channel.invokeMethod<bool>('consumeRequiresReauth');
      return result ?? false;
    } catch (_) {
      return false;
    }
  }
}
