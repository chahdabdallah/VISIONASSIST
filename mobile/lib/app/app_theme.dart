import 'package:flutter/material.dart';

/// VISIONASSIST "Signal" theme: ink background, violet-to-cyan accent and
/// Atkinson Hyperlegible, a typeface designed for low-vision readers.
/// Only appearance lives here; no behaviour depends on it.
class AppColors {
  AppColors._();

  static const ink = Color(0xFF0D1014);
  static const panel = Color(0xFF161B22);
  static const line = Color(0xFF2A313B);
  static const lineStrong = Color(0xFF3A424D);
  static const text = Color(0xFFF3EFE7);
  static const soft = Color(0xFFD9D4CB);
  static const muted = Color(0xFFA8B0BA);
  static const violet = Color(0xFFC29BFF);
  static const violetLine = Color(0xFFB98AFF);
  static const accent = Color(0xFF8E80FF);
  static const cyan = Color(0xFF6FD3EE);
  static const danger = Color(0xFFFF8A7A);

  /// The signature violet-to-cyan gradient.
  static const gradient = LinearGradient(
    begin: Alignment.topLeft,
    end: Alignment.bottomRight,
    colors: [Color(0xFFA24DFF), Color(0xFF7E8BFF), Color(0xFF5ED4FF)],
  );

  /// A lighter version of the gradient for text on the dark background.
  static const textGradient = LinearGradient(
    colors: [Color(0xFFC29BFF), Color(0xFF8FB0FF), Color(0xFF7FDBFF)],
  );
}

class AppTheme {
  AppTheme._();

  static const fontFamily = 'AtkinsonHyperlegible';

  static Widget _gradientBackground(
    BuildContext context,
    Set<WidgetState> states,
    Widget? child,
  ) {
    final disabled = states.contains(WidgetState.disabled);
    return DecoratedBox(
      decoration: BoxDecoration(
        gradient: disabled ? null : AppColors.gradient,
        color: disabled ? AppColors.line : null,
        borderRadius: BorderRadius.circular(18),
      ),
      child: child,
    );
  }

  static final ButtonStyle _primaryStyle = ButtonStyle(
    backgroundColor: const WidgetStatePropertyAll(Colors.transparent),
    foregroundColor: WidgetStateProperty.resolveWith(
      (states) => states.contains(WidgetState.disabled)
          ? AppColors.muted
          : AppColors.ink,
    ),
    overlayColor: WidgetStatePropertyAll(AppColors.ink.withValues(alpha: 0.08)),
    shadowColor: const WidgetStatePropertyAll(Colors.transparent),
    elevation: const WidgetStatePropertyAll(0),
    minimumSize: const WidgetStatePropertyAll(Size.fromHeight(60)),
    padding: const WidgetStatePropertyAll(
      EdgeInsets.symmetric(horizontal: 20, vertical: 14),
    ),
    shape: WidgetStatePropertyAll(
      RoundedRectangleBorder(borderRadius: BorderRadius.circular(18)),
    ),
    textStyle: const WidgetStatePropertyAll(
      TextStyle(
        fontFamily: fontFamily,
        fontSize: 18,
        fontWeight: FontWeight.w700,
      ),
    ),
    iconSize: const WidgetStatePropertyAll(24),
    backgroundBuilder: _gradientBackground,
  );

  static ThemeData get signal {
    const scheme = ColorScheme(
      brightness: Brightness.dark,
      primary: AppColors.accent,
      onPrimary: AppColors.ink,
      primaryContainer: Color(0xFF2A2350),
      onPrimaryContainer: AppColors.text,
      secondary: AppColors.cyan,
      onSecondary: AppColors.ink,
      secondaryContainer: Color(0xFF173A44),
      onSecondaryContainer: AppColors.text,
      tertiary: AppColors.violet,
      onTertiary: AppColors.ink,
      error: AppColors.danger,
      onError: AppColors.ink,
      surface: AppColors.ink,
      onSurface: AppColors.text,
      surfaceContainerLowest: AppColors.ink,
      surfaceContainerLow: AppColors.panel,
      surfaceContainer: AppColors.panel,
      surfaceContainerHigh: AppColors.panel,
      surfaceContainerHighest: Color(0xFF1E242D),
      onSurfaceVariant: AppColors.muted,
      outline: AppColors.lineStrong,
      outlineVariant: AppColors.line,
    );

    final outlinedShape = RoundedRectangleBorder(
      borderRadius: BorderRadius.circular(18),
    );

    return ThemeData(
      useMaterial3: true,
      brightness: Brightness.dark,
      colorScheme: scheme,
      fontFamily: fontFamily,
      scaffoldBackgroundColor: AppColors.ink,
      canvasColor: AppColors.ink,
      dividerColor: AppColors.line,
      appBarTheme: const AppBarTheme(
        centerTitle: true,
        backgroundColor: AppColors.ink,
        surfaceTintColor: Colors.transparent,
        foregroundColor: AppColors.text,
        elevation: 0,
        titleTextStyle: TextStyle(
          fontFamily: fontFamily,
          fontSize: 18,
          fontWeight: FontWeight.w700,
          letterSpacing: 1.6,
          color: AppColors.text,
        ),
      ),
      textTheme: const TextTheme(
        headlineLarge: TextStyle(
          fontSize: 34,
          fontWeight: FontWeight.w700,
          height: 1.1,
          color: AppColors.text,
        ),
        titleLarge: TextStyle(
          fontSize: 22,
          fontWeight: FontWeight.w700,
          color: AppColors.text,
        ),
        bodyLarge: TextStyle(fontSize: 18, color: AppColors.text),
        bodyMedium: TextStyle(fontSize: 16, color: AppColors.soft),
        bodySmall: TextStyle(fontSize: 14, color: AppColors.muted),
      ),
      iconTheme: const IconThemeData(color: AppColors.text),
      elevatedButtonTheme: ElevatedButtonThemeData(style: _primaryStyle),
      filledButtonTheme: FilledButtonThemeData(style: _primaryStyle),
      outlinedButtonTheme: OutlinedButtonThemeData(
        style: OutlinedButton.styleFrom(
          minimumSize: const Size(0, 56),
          foregroundColor: AppColors.text,
          backgroundColor: AppColors.panel,
          disabledForegroundColor: AppColors.muted,
          side: const BorderSide(color: AppColors.lineStrong, width: 1.5),
          shape: outlinedShape,
          padding: const EdgeInsets.symmetric(horizontal: 20, vertical: 14),
          textStyle: const TextStyle(
            fontFamily: fontFamily,
            fontSize: 18,
            fontWeight: FontWeight.w700,
          ),
        ),
      ),
      textButtonTheme: TextButtonThemeData(
        style: TextButton.styleFrom(
          minimumSize: const Size(0, 48),
          foregroundColor: AppColors.violet,
        ),
      ),
      iconButtonTheme: IconButtonThemeData(
        style: IconButton.styleFrom(
          minimumSize: const Size(48, 48),
          foregroundColor: AppColors.text,
        ),
      ),
      inputDecorationTheme: InputDecorationTheme(
        filled: true,
        fillColor: AppColors.panel,
        labelStyle: const TextStyle(color: AppColors.muted),
        floatingLabelStyle: const TextStyle(color: AppColors.violet),
        border: OutlineInputBorder(
          borderRadius: BorderRadius.circular(14),
          borderSide: const BorderSide(color: AppColors.lineStrong),
        ),
        enabledBorder: OutlineInputBorder(
          borderRadius: BorderRadius.circular(14),
          borderSide: const BorderSide(color: AppColors.lineStrong, width: 1.5),
        ),
        focusedBorder: OutlineInputBorder(
          borderRadius: BorderRadius.circular(14),
          borderSide: const BorderSide(color: AppColors.violetLine, width: 2),
        ),
      ),
      cardTheme: CardThemeData(
        color: AppColors.panel,
        surfaceTintColor: Colors.transparent,
        elevation: 0,
        shape: RoundedRectangleBorder(
          borderRadius: BorderRadius.circular(20),
          side: const BorderSide(color: AppColors.line, width: 1.5),
        ),
      ),
      segmentedButtonTheme: SegmentedButtonThemeData(
        style: ButtonStyle(
          minimumSize: const WidgetStatePropertyAll(Size(0, 52)),
          side: const WidgetStatePropertyAll(
            BorderSide(color: AppColors.lineStrong, width: 1.5),
          ),
          backgroundColor: WidgetStateProperty.resolveWith(
            (states) => states.contains(WidgetState.selected)
                ? AppColors.accent.withValues(alpha: 0.22)
                : AppColors.panel,
          ),
          foregroundColor: const WidgetStatePropertyAll(AppColors.text),
        ),
      ),
      chipTheme: const ChipThemeData(
        backgroundColor: AppColors.panel,
        side: BorderSide(color: AppColors.lineStrong),
        labelStyle: TextStyle(color: AppColors.text),
      ),
      progressIndicatorTheme: const ProgressIndicatorThemeData(
        color: AppColors.violet,
      ),
      snackBarTheme: const SnackBarThemeData(
        backgroundColor: AppColors.panel,
        contentTextStyle: TextStyle(color: AppColors.text, fontSize: 16),
      ),
      dialogTheme: const DialogThemeData(
        backgroundColor: AppColors.panel,
        surfaceTintColor: Colors.transparent,
      ),
      listTileTheme: const ListTileThemeData(
        iconColor: AppColors.violet,
        textColor: AppColors.text,
      ),
    );
  }

  /// Kept for compatibility with older code that asked for the light theme.
  static ThemeData get light => signal;
}
