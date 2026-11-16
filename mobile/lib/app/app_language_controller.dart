import 'package:flutter/material.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:shared_preferences/shared_preferences.dart';

const _languagePreferenceKey = 'visionassist.ui_language';

final appLanguageProvider = NotifierProvider<AppLanguageController, Locale>(
  AppLanguageController.new,
);

class AppLanguageController extends Notifier<Locale> {
  AppLanguageController([this._initialLocale]);

  final Locale? _initialLocale;

  static Future<Locale> loadSavedLocale() async {
    final preferences = await SharedPreferences.getInstance();
    final language = preferences.getString(_languagePreferenceKey);
    return language == 'fr' ? const Locale('fr') : const Locale('en');
  }

  @override
  Locale build() => _initialLocale ?? const Locale('en');

  Future<void> setLanguage(String languageCode) async {
    if (languageCode != 'en' && languageCode != 'fr') return;
    final next = Locale(languageCode);
    if (state == next) return;
    state = next;
    final preferences = await SharedPreferences.getInstance();
    await preferences.setString(_languagePreferenceKey, languageCode);
  }
}
