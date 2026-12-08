import 'dart:convert';
import 'dart:io';
import 'dart:typed_data';
import 'package:http/http.dart' as http;

import '../config/app_config.dart';

class ApiException implements Exception {
  final int statusCode;
  final String message;
  final String? code;
  final Map<String, dynamic>? body;

  ApiException({
    required this.statusCode,
    required this.message,
    this.code,
    this.body,
  });

  @override
  String toString() => message;
}

class ApiClient {
  String? _token;
  String? _installationUuid;
  final VoidCallback? onUnauthorized;
  final http.Client? _client;

  ApiClient({this.onUnauthorized, http.Client? client}) : _client = client;

  Future<http.Response> _send(Future<http.Response> Function(http.Client c) fn) async {
    if (_client != null) {
      return fn(_client);
    }
    final client = http.Client();
    try {
      return await fn(client);
    } finally {
      client.close();
    }
  }

  void setCredentials({String? token, String? installationUuid}) {
    _token = token;
    _installationUuid = installationUuid;
  }

  Map<String, String> _headers({bool isJson = true}) {
    final headers = <String, String>{};
    if (isJson) {
      headers['Content-Type'] = 'application/json';
    }
    headers['Accept'] = 'application/json';
    if (_token != null && _token!.isNotEmpty) {
      headers['Authorization'] = 'Bearer $_token';
    }
    if (_installationUuid != null && _installationUuid!.isNotEmpty) {
      headers['X-Installation-UUID'] = _installationUuid!;
    }
    return headers;
  }

  Uri _uri(String path, [Map<String, String>? query]) {
    final cleanPath = path.startsWith('/') ? path : '/$path';
    final uri = Uri.parse('${AppConfig.apiBaseUrl}$cleanPath');
    if (query != null && query.isNotEmpty) {
      return uri.replace(queryParameters: query);
    }
    return uri;
  }

  Future<Map<String, dynamic>> get(String path, {Map<String, String>? query}) async {
    final res = await _send((c) => c.get(_uri(path, query), headers: _headers())).timeout(const Duration(seconds: 25));
    return _decodeResponse(res);
  }

  Future<Map<String, dynamic>> post(String path, [Map<String, dynamic>? body]) async {
    final res = await _send(
      (c) => c.post(_uri(path), headers: _headers(), body: jsonEncode(body ?? {})),
    ).timeout(const Duration(seconds: 25));
    return _decodeResponse(res);
  }

  Future<Map<String, dynamic>> put(String path, Map<String, dynamic> body) async {
    final res = await _send(
      (c) => c.put(_uri(path), headers: _headers(), body: jsonEncode(body)),
    ).timeout(const Duration(seconds: 25));
    return _decodeResponse(res);
  }

  Future<Map<String, dynamic>> patch(String path, Map<String, dynamic> body) async {
    final res = await _send(
      (c) => c.patch(_uri(path), headers: _headers(), body: jsonEncode(body)),
    ).timeout(const Duration(seconds: 25));
    return _decodeResponse(res);
  }

  Future<Map<String, dynamic>> delete(String path) async {
    final res = await _send((c) => c.delete(_uri(path), headers: _headers())).timeout(const Duration(seconds: 25));
    return _decodeResponse(res);
  }

  Future<Map<String, dynamic>> multipartPost(
    String path, {
    Map<String, String>? fields,
    List<http.MultipartFile>? files,
  }) async {
    final request = http.MultipartRequest('POST', _uri(path));
    request.headers.addAll(_headers(isJson: false));
    if (fields != null) request.fields.addAll(fields);
    if (files != null) request.files.addAll(files);

    final streamed = await request.send().timeout(const Duration(seconds: 60));
    final res = await http.Response.fromStream(streamed);
    return _decodeResponse(res);
  }

  Future<Uint8List> downloadBytes(String path) async {
    final res = await http
        .get(_uri(path), headers: _headers(isJson: false))
        .timeout(const Duration(seconds: 30));
    if (res.statusCode >= 200 && res.statusCode < 300) {
      return res.bodyBytes;
    }
    throw ApiException(statusCode: res.statusCode, message: 'Failed to download file.');
  }

  Map<String, dynamic> _decodeResponse(http.Response res) {
    Map<String, dynamic> parsed = {};
    if (res.body.isNotEmpty) {
      try {
        final raw = jsonDecode(res.body);
        if (raw is Map<String, dynamic>) {
          parsed = raw;
        }
      } catch (_) {}
    }

    if (res.statusCode >= 200 && res.statusCode < 300) {
      return parsed;
    }

    if (res.statusCode == 401 && onUnauthorized != null) {
      onUnauthorized!();
    }

    final message = _extractErrorMessage(parsed, res.statusCode);
    throw ApiException(
      statusCode: res.statusCode,
      message: message,
      code: parsed['code']?.toString(),
      body: parsed,
    );
  }

  String _extractErrorMessage(Map<String, dynamic> body, int statusCode) {
    if (body['detail'] != null) return body['detail'].toString();
    if (body['non_field_errors'] is List && (body['non_field_errors'] as List).isNotEmpty) {
      return body['non_field_errors'].first.toString();
    }
    for (final entry in body.entries) {
      if (entry.value is List && (entry.value as List).isNotEmpty) {
        return '${entry.key}: ${entry.value.first}';
      }
      if (entry.value is String && (entry.value as String).isNotEmpty) {
        return entry.value as String;
      }
    }
    if (statusCode == HttpStatus.unauthorized) return 'Authentication required.';
    return 'Request failed (HTTP $statusCode).';
  }
}

typedef VoidCallback = void Function();
