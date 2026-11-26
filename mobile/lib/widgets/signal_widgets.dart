import 'package:flutter/material.dart';

import '../app/app_theme.dart';

/// Shared building blocks of the VISIONASSIST "Signal" phone design.
/// They only draw things; every action is passed in by the screens.

/// Large gradient button for the one main action of a screen.
class SignalPrimaryButton extends StatelessWidget {
  const SignalPrimaryButton({
    super.key,
    required this.label,
    required this.onPressed,
    this.icon,
  });

  final String label;
  final VoidCallback? onPressed;
  final IconData? icon;

  @override
  Widget build(BuildContext context) {
    // One line only: a long label (or a large system font) shrinks a little
    // instead of being cut in half.
    final text = FittedBox(
      fit: BoxFit.scaleDown,
      child: Text(
        label,
        maxLines: 1,
        textAlign: TextAlign.center,
        style: const TextStyle(fontSize: 20, fontWeight: FontWeight.w700),
      ),
    );
    return SizedBox(
      height: 64,
      width: double.infinity,
      child: icon == null
          ? ElevatedButton(onPressed: onPressed, child: text)
          : ElevatedButton.icon(
              onPressed: onPressed,
              icon: Icon(icon, size: 26),
              label: text,
            ),
    );
  }
}

/// Dark outlined button for second actions.
class SignalSecondaryButton extends StatelessWidget {
  const SignalSecondaryButton({
    super.key,
    required this.label,
    required this.onPressed,
    this.icon,
    this.color,
  });

  final String label;
  final VoidCallback? onPressed;
  final IconData? icon;
  final Color? color;

  @override
  Widget build(BuildContext context) {
    final style = color == null
        ? null
        : OutlinedButton.styleFrom(foregroundColor: color);
    final text = Text(
      label,
      textAlign: TextAlign.center,
      overflow: TextOverflow.ellipsis,
    );
    return SizedBox(
      height: 56,
      width: double.infinity,
      child: icon == null
          ? OutlinedButton(onPressed: onPressed, style: style, child: text)
          : OutlinedButton.icon(
              onPressed: onPressed,
              style: style,
              icon: Icon(icon, size: 22),
              label: text,
            ),
    );
  }
}

/// Violet text-only button for light actions such as "Cancel".
class SignalTextButton extends StatelessWidget {
  const SignalTextButton({
    super.key,
    required this.label,
    required this.onPressed,
    this.icon,
  });

  final String label;
  final VoidCallback? onPressed;
  final IconData? icon;

  @override
  Widget build(BuildContext context) {
    const style = TextStyle(fontSize: 17, fontWeight: FontWeight.w700);
    return SizedBox(
      height: 48,
      width: double.infinity,
      child: icon == null
          ? TextButton(
              onPressed: onPressed,
              child: Text(label, style: style, textAlign: TextAlign.center),
            )
          : TextButton.icon(
              onPressed: onPressed,
              icon: Icon(icon, size: 20),
              label: Text(label, style: style),
            ),
    );
  }
}

/// Rounded dark panel.
class SignalCard extends StatelessWidget {
  const SignalCard({
    super.key,
    required this.child,
    this.padding = const EdgeInsets.all(20),
    this.borderColor = AppColors.line,
  });

  final Widget child;
  final EdgeInsetsGeometry padding;
  final Color borderColor;

  @override
  Widget build(BuildContext context) {
    return Container(
      padding: padding,
      decoration: BoxDecoration(
        color: AppColors.panel,
        borderRadius: BorderRadius.circular(24),
        border: Border.all(color: borderColor),
      ),
      child: child,
    );
  }
}

/// Square icon tile used at the start of setting rows and empty states.
class SignalIconTile extends StatelessWidget {
  const SignalIconTile({
    super.key,
    required this.icon,
    this.size = 44,
    this.iconSize = 22,
    this.color = AppColors.violet,
    this.background = const Color(0xFF1F2530),
    this.circle = false,
  });

  final IconData icon;
  final double size;
  final double iconSize;
  final Color color;
  final Color background;
  final bool circle;

  @override
  Widget build(BuildContext context) {
    return Container(
      width: size,
      height: size,
      decoration: BoxDecoration(
        color: background,
        borderRadius: circle ? null : BorderRadius.circular(size * 0.32),
        shape: circle ? BoxShape.circle : BoxShape.rectangle,
      ),
      child: Icon(icon, size: iconSize, color: color),
    );
  }
}

/// Small rounded label, for example "Paired with your laptop".
class SignalChip extends StatelessWidget {
  const SignalChip({
    super.key,
    required this.label,
    required this.foreground,
    required this.background,
    this.dotColor,
    this.icon,
  });

  final String label;
  final Color foreground;
  final Color background;
  final Color? dotColor;
  final IconData? icon;

  @override
  Widget build(BuildContext context) {
    return Container(
      constraints: const BoxConstraints(minHeight: 36),
      padding: const EdgeInsets.symmetric(horizontal: 14, vertical: 7),
      decoration: BoxDecoration(
        color: background,
        borderRadius: BorderRadius.circular(18),
      ),
      child: Row(
        mainAxisSize: MainAxisSize.min,
        children: [
          if (dotColor != null) ...[
            Container(
              width: 9,
              height: 9,
              decoration: BoxDecoration(
                color: dotColor,
                shape: BoxShape.circle,
              ),
            ),
            const SizedBox(width: 8),
          ],
          if (icon != null) ...[
            Icon(icon, size: 18, color: foreground),
            const SizedBox(width: 8),
          ],
          Flexible(
            child: Text(
              label,
              style: TextStyle(
                color: foreground,
                fontSize: 15,
                fontWeight: FontWeight.w700,
              ),
            ),
          ),
        ],
      ),
    );
  }
}

/// "LIVE" badge drawn over the camera preview.
class SignalLivePill extends StatelessWidget {
  const SignalLivePill({super.key, required this.label});

  final String label;

  @override
  Widget build(BuildContext context) {
    return Container(
      height: 32,
      padding: const EdgeInsets.symmetric(horizontal: 12),
      decoration: BoxDecoration(
        color: AppColors.ink.withValues(alpha: 0.72),
        borderRadius: BorderRadius.circular(16),
      ),
      child: Row(
        mainAxisSize: MainAxisSize.min,
        children: [
          Container(
            width: 10,
            height: 10,
            decoration: BoxDecoration(
              color: AppColors.cyan,
              shape: BoxShape.circle,
              boxShadow: [
                BoxShadow(
                  color: AppColors.cyan.withValues(alpha: 0.3),
                  spreadRadius: 4,
                ),
              ],
            ),
          ),
          const SizedBox(width: 8),
          Text(
            label,
            style: const TextStyle(
              color: AppColors.text,
              fontSize: 14,
              fontWeight: FontWeight.w700,
              letterSpacing: 1.1,
            ),
          ),
        ],
      ),
    );
  }
}

/// One option of [SignalChoice].
class SignalChoiceOption {
  const SignalChoiceOption({
    required this.value,
    required this.label,
    required this.semanticLabel,
  });

  final String value;
  final String label;
  final String semanticLabel;
}

/// Short-label segmented choice (Auto | EN | FR) that never wraps.
class SignalChoice extends StatelessWidget {
  const SignalChoice({
    super.key,
    required this.options,
    required this.selected,
    required this.onChanged,
    required this.groupLabel,
  });

  final List<SignalChoiceOption> options;
  final String selected;
  final ValueChanged<String>? onChanged;
  final String groupLabel;

  @override
  Widget build(BuildContext context) {
    return Semantics(
      container: true,
      label: groupLabel,
      child: Container(
        padding: const EdgeInsets.all(6),
        decoration: BoxDecoration(
          color: AppColors.panel,
          borderRadius: BorderRadius.circular(20),
          border: Border.all(color: AppColors.line),
        ),
        child: Row(
          children: [
            for (var i = 0; i < options.length; i++) ...[
              if (i > 0) const SizedBox(width: 6),
              Expanded(child: _segment(options[i])),
            ],
          ],
        ),
      ),
    );
  }

  Widget _segment(SignalChoiceOption option) {
    final on = option.value == selected;
    return Semantics(
      button: true,
      selected: on,
      enabled: onChanged != null,
      label: option.semanticLabel,
      excludeSemantics: true,
      child: Material(
        color: on ? const Color(0xFF2B2147) : Colors.transparent,
        shape: RoundedRectangleBorder(
          borderRadius: BorderRadius.circular(15),
          side: on
              ? const BorderSide(color: AppColors.violet, width: 1.5)
              : BorderSide.none,
        ),
        clipBehavior: Clip.antiAlias,
        child: InkWell(
          onTap: onChanged == null ? null : () => onChanged!(option.value),
          child: SizedBox(
            height: 52,
            child: Center(
              child: Text(
                option.label,
                maxLines: 1,
                overflow: TextOverflow.ellipsis,
                style: TextStyle(
                  fontSize: 18,
                  fontWeight: FontWeight.w700,
                  color: on ? AppColors.text : const Color(0xFFC8CED8),
                ),
              ),
            ),
          ),
        ),
      ),
    );
  }
}

/// Labelled text field with a leading icon, as in the sign-in design.
class SignalField extends StatelessWidget {
  const SignalField({
    super.key,
    required this.label,
    required this.controller,
    required this.icon,
    this.hint,
    this.helper,
    this.obscure = false,
    this.keyboardType,
    this.enabled = true,
    this.trailing,
  });

  final String label;
  final TextEditingController controller;
  final IconData icon;
  final String? hint;
  final String? helper;
  final bool obscure;
  final TextInputType? keyboardType;
  final bool enabled;
  final Widget? trailing;

  @override
  Widget build(BuildContext context) {
    return Column(
      crossAxisAlignment: CrossAxisAlignment.stretch,
      children: [
        Padding(
          padding: const EdgeInsets.only(bottom: 8),
          child: Text(
            label,
            style: const TextStyle(
              fontSize: 15,
              fontWeight: FontWeight.w700,
              color: Color(0xFFB4BCC8),
            ),
          ),
        ),
        Semantics(
          label: label,
          textField: true,
          child: TextField(
          controller: controller,
          obscureText: obscure,
          autocorrect: false,
          enableSuggestions: !obscure,
          keyboardType: keyboardType,
          enabled: enabled,
          style: const TextStyle(fontSize: 18, color: AppColors.text),
          decoration: InputDecoration(
            hintText: hint,
            hintStyle: const TextStyle(color: Color(0xFF6E7785)),
            prefixIcon: Icon(icon, color: const Color(0xFF7D8694)),
            suffixIcon: trailing,
            fillColor: const Color(0xFF11151B),
            contentPadding: const EdgeInsets.symmetric(
              horizontal: 16,
              vertical: 16,
            ),
            border: OutlineInputBorder(
              borderRadius: BorderRadius.circular(16),
              borderSide: const BorderSide(color: Color(0xFF343C48)),
            ),
            enabledBorder: OutlineInputBorder(
              borderRadius: BorderRadius.circular(16),
              borderSide: const BorderSide(
                color: Color(0xFF343C48),
                width: 1.5,
              ),
            ),
            focusedBorder: OutlineInputBorder(
              borderRadius: BorderRadius.circular(16),
              borderSide: const BorderSide(color: AppColors.violetLine, width: 2),
            ),
          ),
        ),
        ),
        if (helper != null)
          Padding(
            padding: const EdgeInsets.only(top: 8),
            child: Text(
              helper!,
              style: const TextStyle(fontSize: 14, color: Color(0xFF8E97A4)),
            ),
          ),
      ],
    );
  }
}

/// Round gradient button with soft rings, used to ask a question.
class SignalRoundButton extends StatelessWidget {
  const SignalRoundButton({
    super.key,
    required this.icon,
    required this.semanticLabel,
    required this.onPressed,
    this.size = 168,
    this.rings = true,
    this.ringColor = const Color(0xFF7E8BFF),
  });

  final IconData icon;
  final String semanticLabel;
  final VoidCallback? onPressed;
  final double size;
  final bool rings;
  final Color ringColor;

  @override
  Widget build(BuildContext context) {
    final ringGap = size * 0.155;
    return SizedBox(
      width: size + (rings ? ringGap * 4 : 0),
      height: size + (rings ? ringGap * 4 : 0),
      child: Stack(
        alignment: Alignment.center,
        children: [
          if (rings) ...[
            _ring(size + ringGap * 4, 0.16),
            _ring(size + ringGap * 2, 0.35),
          ],
          Semantics(
            button: true,
            enabled: onPressed != null,
            label: semanticLabel,
            excludeSemantics: true,
            child: Material(
              shape: const CircleBorder(),
              clipBehavior: Clip.antiAlias,
              color: Colors.transparent,
              child: Ink(
                width: size,
                height: size,
                decoration: BoxDecoration(
                  shape: BoxShape.circle,
                  gradient: onPressed == null ? null : AppColors.gradient,
                  color: onPressed == null ? AppColors.line : null,
                ),
                child: InkWell(
                  customBorder: const CircleBorder(),
                  onTap: onPressed,
                  child: Icon(
                    icon,
                    size: size * 0.36,
                    color: onPressed == null ? AppColors.muted : AppColors.ink,
                  ),
                ),
              ),
            ),
          ),
        ],
      ),
    );
  }

  Widget _ring(double diameter, double opacity) => IgnorePointer(
    child: Container(
      width: diameter,
      height: diameter,
      decoration: BoxDecoration(
        shape: BoxShape.circle,
        border: Border.all(
          color: ringColor.withValues(alpha: opacity),
          width: 2,
        ),
      ),
    ),
  );
}

/// Dark camera-shaped placeholder shown when no live video is available.
class SignalCameraPlaceholder extends StatelessWidget {
  const SignalCameraPlaceholder({
    super.key,
    required this.child,
    this.dashed = false,
    this.radius = 28,
  });

  final Widget child;
  final bool dashed;
  final double radius;

  @override
  Widget build(BuildContext context) {
    return Container(
      decoration: BoxDecoration(
        color: const Color(0xFF12161C),
        borderRadius: BorderRadius.circular(radius),
        border: Border.all(
          color: dashed ? const Color(0xFF343C48) : AppColors.line,
          width: dashed ? 1.5 : 1,
        ),
      ),
      child: Center(
        child: SingleChildScrollView(
          padding: const EdgeInsets.all(16),
          child: child,
        ),
      ),
    );
  }
}

/// Speech bubble that repeats the recognised question.
class SignalAskedBubble extends StatelessWidget {
  const SignalAskedBubble({
    super.key,
    required this.caption,
    required this.text,
  });

  final String caption;
  final String text;

  @override
  Widget build(BuildContext context) {
    return Align(
      alignment: Alignment.centerRight,
      child: ConstrainedBox(
        constraints: const BoxConstraints(maxWidth: 320),
        child: Container(
          padding: const EdgeInsets.fromLTRB(18, 14, 18, 14),
          decoration: const BoxDecoration(
            color: Color(0xFF2B2147),
            borderRadius: BorderRadius.only(
              topLeft: Radius.circular(22),
              topRight: Radius.circular(22),
              bottomLeft: Radius.circular(22),
              bottomRight: Radius.circular(6),
            ),
          ),
          child: Column(
            crossAxisAlignment: CrossAxisAlignment.start,
            children: [
              Text(
                caption,
                style: const TextStyle(
                  fontSize: 13,
                  fontWeight: FontWeight.w700,
                  color: AppColors.violet,
                  letterSpacing: 0.8,
                ),
              ),
              const SizedBox(height: 4),
              Text(
                text,
                style: const TextStyle(
                  fontSize: 18,
                  height: 1.4,
                  color: AppColors.text,
                ),
              ),
            ],
          ),
        ),
      ),
    );
  }
}

/// The VISIONASSIST mark: two gradient rings around a dot.
class SignalMark extends StatelessWidget {
  const SignalMark({super.key, this.size = 32});

  final double size;

  @override
  Widget build(BuildContext context) {
    return SizedBox(
      width: size,
      height: size,
      child: Stack(
        alignment: Alignment.center,
        children: [
          _ring(size * 0.9, 0.45),
          _ring(size * 0.575, 0.8),
          Container(
            width: size * 0.25,
            height: size * 0.25,
            decoration: const BoxDecoration(
              shape: BoxShape.circle,
              gradient: AppColors.gradient,
            ),
          ),
        ],
      ),
    );
  }

  Widget _ring(double d, double opacity) => Container(
    width: d,
    height: d,
    decoration: BoxDecoration(
      shape: BoxShape.circle,
      border: Border.all(
        color: const Color(0xFF7E8BFF).withValues(alpha: opacity),
        width: size * 0.0625,
      ),
    ),
  );
}

/// Scrollable column that also fills the screen, so a [Spacer] inside it
/// pushes buttons to the bottom on tall phones and scrolls on small ones.
/// Never put live video inside it.
class SignalFillScroll extends StatelessWidget {
  const SignalFillScroll({
    super.key,
    required this.children,
    this.padding = const EdgeInsets.fromLTRB(24, 8, 24, 28),
    this.spacing = 16,
  });

  final List<Widget> children;
  final EdgeInsets padding;
  final double spacing;

  @override
  Widget build(BuildContext context) {
    return LayoutBuilder(
      builder: (context, constraints) => SingleChildScrollView(
        padding: padding,
        child: ConstrainedBox(
          constraints: BoxConstraints(
            minHeight: (constraints.maxHeight - padding.vertical).clamp(
              0.0,
              double.infinity,
            ),
          ),
          child: IntrinsicHeight(
            child: Column(
              crossAxisAlignment: CrossAxisAlignment.stretch,
              spacing: spacing,
              children: children,
            ),
          ),
        ),
      ),
    );
  }
}
