import 'package:flutter/foundation.dart';
import 'package:flutter/widgets.dart';

class AppLocalizations {
  const AppLocalizations(this.locale);

  final Locale locale;
  bool get isFrench => locale.languageCode == 'fr';

  static AppLocalizations of(BuildContext context) =>
      Localizations.of<AppLocalizations>(context, AppLocalizations) ??
      const AppLocalizations(Locale('en'));

  String get(String key) => (isFrench ? _french : _english)[key] ?? key;

  static const LocalizationsDelegate<AppLocalizations> delegate =
      _AppLocalizationsDelegate();
}

class _AppLocalizationsDelegate
    extends LocalizationsDelegate<AppLocalizations> {
  const _AppLocalizationsDelegate();

  @override
  bool isSupported(Locale locale) =>
      locale.languageCode == 'en' || locale.languageCode == 'fr';

  @override
  Future<AppLocalizations> load(Locale locale) =>
      SynchronousFuture<AppLocalizations>(AppLocalizations(locale));

  @override
  bool shouldReload(_AppLocalizationsDelegate old) => false;
}

const _english = <String, String>{
  'settings': 'Settings',
  'openSettings': 'Open settings',
  'yourVisualAssistant': 'Your Visual Assistant',
  'describeSurroundings': 'Describe your surroundings through voice.',
  'startCamera': 'Start Camera',
  'voiceQuestion': 'Voice Question',
  'connected': 'Connected',
  'notConnected': 'Not connected',
  'live': 'Live',
  'reconnecting': 'Reconnecting',
  'assistiveDisclaimer': 'VISIONASSIST is an assistive tool, not a replacement for a white cane, guide dog, or other mobility support. It cannot guarantee that a route or obstacle is safe.',
  'connection': 'Connection',
  'retry': 'Retry',
  'streamingHelp': 'Streaming credentials are issued by FastAPI. Camera capture does not restart automatically after backgrounding.',
  'cameraPermissionError': 'Camera permission is required to start streaming.',
  'microphonePermissionError':
      'Microphone permission is required to record a question.',
  'sessionUnavailable': 'The session service is unavailable. Please try again.',
  'cannotConnect': 'Cannot connect to FastAPI.',
  'signInFailed': 'Unable to sign in.',
  'startSessionFirst': 'Start a camera session before asking a question.',
  'activeSessionRecordingRequired':
      'A signed-in active session and recording are required.',
  'audioUnavailable': 'Unable to play answer audio.',
  'connectTitle': 'Connect to VISIONASSIST',
  'pairThisPhone': 'Pair this phone',
  'pairingInstructions': 'On the laptop dashboard, open Live Stream and scan the Pair phone QR code. This saves only server addresses—never your email, password, or access token.',
  'scanPairingCode': 'Scan pairing QR code',
  'backendAddress': 'FastAPI address',
  'livekitAddress': 'LiveKit address',
  'manualConnectionHelp': 'Manual entry is useful for a stable Tailscale hostname. Use the exact endpoints shown by the dashboard.',
  'saving': 'Saving…',
  'saveConnection': 'Save connection',
  'connectionSaved': 'Connection saved. Sign in or start a new session.',
  'scanPairingTitle': 'Scan pairing QR code',
  'pairPhone': 'Pair this phone with the dashboard',
  'language': 'Language',
  'english': 'English',
  'french': 'Français',
  'accessibility': 'Accessibility',
  'accessibilityHelp': 'VISIONASSIST follows Android text size and TalkBack settings. You can change them in Android Settings → Accessibility.',
  'about': 'About',
  'cameraSession': 'Camera Session',
  'status': 'Status',
  'backendEmail': 'Backend email',
  'backendPassword': 'Backend password',
  'signIn': 'Sign In',
  'signingIn': 'Signing in…',
  'signedIn': 'Signed in to FastAPI.',
  'signOut': 'Sign Out',
  'resumeCamera': 'Resume Camera',
  'stopCamera': 'Stop Camera',
  'askVoiceQuestion': 'Ask a Voice Question',
  'stopSession': 'Stop Session',
  'voiceQuestionTitle': 'Voice Question',
  'askQuestion': 'Ask a question',
  'auto': 'Auto',
  'autoLanguageHelp': 'Auto detects English or French from your question.',
  'startRecording': 'Start Recording',
  'stopRecording': 'Stop Recording',
  'submitQuestion': 'Submit Question',
  'cancelRecording': 'Cancel Recording',
  'playAnswer': 'Play Answer',
  'replayAnswer': 'Replay Answer',
  'stopAnswer': 'Stop Answer',
  'resumeChecking': 'Resume Checking',
  'noActiveSession': 'No active camera session available.',
  'recordingCaptured': 'Recording captured and ready to submit.',
  'uncertainty': 'The backend marked this answer as uncertain because visual evidence was limited. Confirm important details directly.',
  'connectionUnavailable':
      'The session service is unavailable. Check the connection and try again.',
  'unknown': 'Unknown',
  'cameraPermission': 'Camera permission is needed to start streaming. Allow camera access in Android Settings, then try again.',
  'microphonePermission': 'Microphone permission is needed to record a question. Allow microphone access in Android Settings, then try again.',
  'languageSelection': 'Answer language',
  'recordingProgress': 'Recording time: {time} of 00:30',
  'recognizedQuestion': 'Recognized question: {text}',
  'answer': 'Answer: {text}',
  'evidenceFrames': 'Evidence frames: {ids}',
  'idle': 'Idle',
  'creatingSession': 'Creating session',
  'connecting': 'Connecting',
  'stopping': 'Stopping',
  'stopped': 'Stopped',
  'connectionFailed': 'Connection failed',
  'cameraNotConfigured': 'FastAPI is not configured. Open Settings and pair this phone with the dashboard.',
  'connectionInterrupted': 'Connection interrupted. Attempting to reconnect...',
  'cameraPreview': 'Live camera preview',
  'backendState': 'Backend state: {state}',
  'sessionId': 'Session ID: {id}',
  'liveKitRoom': 'LiveKit room: {room}',
  'questionSearching':
      'Question recognized. Searching recent camera evidence...',
  'processingStatus': 'Status: {status}',
  'assistiveLabel': 'Assistive disclaimer',
  'languageAutoSelected': 'Automatic language detection selected',
  'languageEnglishSelected': 'English answer language selected',
  'languageFrenchSelected': 'French answer language selected',
  'questionProcessing': 'Processing',
  'questionAnswerReady': 'Answer ready. Use Play Answer to hear it.',
  'questionPlaying': 'Playing answer',
  'questionCompleted': 'Answer playback completed',
  'questionFailed': 'Question processing failed',
  'questionCancelled': 'Question cancelled',
  'questionRecorded': 'Recording ready to submit',
  'noSession': 'No active camera session available.',
  'session': 'Session: {id}',
  'previewDuringQuestion': 'Live camera preview while processing the question',
  'questionUploading': 'Uploading question',
  'questionRecording': 'Recording',
  'permissionDenied': 'Permission needed',
};

const _french = <String, String>{
  'settings': 'Paramètres',
  'openSettings': 'Ouvrir les paramètres',
  'yourVisualAssistant': 'Votre assistant visuel',
  'describeSurroundings': 'Décrivez votre environnement par la voix.',
  'startCamera': 'Démarrer la caméra',
  'voiceQuestion': 'Question vocale',
  'connected': 'Connecté',
  'notConnected': 'Non connecté',
  'live': 'En direct',
  'reconnecting': 'Reconnexion en cours',
  'assistiveDisclaimer': 'VISIONASSIST est un outil d’assistance. Il ne remplace pas une canne blanche, un chien-guide ou une autre aide à la mobilité. Il ne peut pas garantir qu’un itinéraire ou un obstacle est sans danger.',
  'connection': 'Connexion',
  'retry': 'Réessayer',
  'streamingHelp': 'FastAPI fournit les identifiants de diffusion. La caméra ne redémarre pas automatiquement après la mise en arrière-plan.',
  'cameraPermissionError':
      'L’autorisation de la caméra est nécessaire pour démarrer la diffusion.',
  'microphonePermissionError': 'L’autorisation du microphone est nécessaire pour enregistrer une question.',
  'sessionUnavailable':
      'Le service de session est indisponible. Veuillez réessayer.',
  'cannotConnect': 'Connexion à FastAPI impossible.',
  'signInFailed': 'Échec de la connexion.',
  'startSessionFirst':
      'Démarrez une session caméra avant de poser une question.',
  'activeSessionRecordingRequired':
      'Une session active connectée et un enregistrement sont nécessaires.',
  'audioUnavailable': 'Impossible de lire la réponse audio.',
  'connectTitle': 'Connexion à VISIONASSIST',
  'pairThisPhone': 'Associer ce téléphone',
  'pairingInstructions': 'Sur le tableau de bord de l’ordinateur, ouvrez Diffusion en direct et scannez le code QR d’association. Seules les adresses du serveur sont enregistrées, jamais votre e-mail, mot de passe ou jeton.',
  'scanPairingCode': 'Scanner le code QR',
  'backendAddress': 'Adresse FastAPI',
  'livekitAddress': 'Adresse LiveKit',
  'manualConnectionHelp': 'La saisie manuelle est utile avec un nom d’hôte Tailscale stable. Utilisez les adresses exactes affichées par le tableau de bord.',
  'saving': 'Enregistrement…',
  'saveConnection': 'Enregistrer la connexion',
  'connectionSaved':
      'Connexion enregistrée. Connectez-vous ou démarrez une nouvelle session.',
  'scanPairingTitle': 'Scanner le code QR',
  'pairPhone': 'Associer ce téléphone au tableau de bord',
  'language': 'Langue',
  'english': 'English',
  'french': 'Français',
  'accessibility': 'Accessibilité',
  'accessibilityHelp': 'VISIONASSIST respecte la taille du texte et les réglages TalkBack d’Android. Vous pouvez les modifier dans Paramètres Android → Accessibilité.',
  'about': 'À propos',
  'cameraSession': 'Session caméra',
  'status': 'État',
  'backendEmail': 'Adresse e-mail du serveur',
  'backendPassword': 'Mot de passe du serveur',
  'signIn': 'Se connecter',
  'signingIn': 'Connexion…',
  'signedIn': 'Connecté à FastAPI.',
  'signOut': 'Se déconnecter',
  'resumeCamera': 'Reprendre la caméra',
  'stopCamera': 'Arrêter la caméra',
  'askVoiceQuestion': 'Poser une question vocale',
  'stopSession': 'Arrêter la session',
  'voiceQuestionTitle': 'Question vocale',
  'askQuestion': 'Posez une question',
  'auto': 'Automatique',
  'autoLanguageHelp':
      'Détecte l’anglais ou le français à partir de votre question.',
  'startRecording': 'Commencer l’enregistrement',
  'stopRecording': 'Arrêter l’enregistrement',
  'submitQuestion': 'Envoyer la question',
  'cancelRecording': 'Annuler l’enregistrement',
  'playAnswer': 'Écouter la réponse',
  'replayAnswer': 'Réécouter la réponse',
  'stopAnswer': 'Arrêter la lecture',
  'resumeChecking': 'Reprendre la vérification',
  'noActiveSession': 'Aucune session caméra active.',
  'recordingCaptured': 'Enregistrement prêt à être envoyé.',
  'uncertainty': 'Le serveur indique que la réponse est incertaine, car les éléments visuels sont limités. Vérifiez directement les détails importants.',
  'connectionUnavailable': 'Le service de session est indisponible. Vérifiez la connexion et réessayez.',
  'unknown': 'Inconnu',
  'cameraPermission': 'L’autorisation de la caméra est nécessaire pour diffuser. Autorisez l’accès à la caméra dans les paramètres Android, puis réessayez.',
  'microphonePermission': 'L’autorisation du microphone est nécessaire pour enregistrer une question. Autorisez l’accès au microphone dans les paramètres Android, puis réessayez.',
  'languageSelection': 'Langue de réponse',
  'recordingProgress': 'Durée : {time} sur 00:30',
  'recognizedQuestion': 'Question reconnue : {text}',
  'answer': 'Réponse : {text}',
  'evidenceFrames': 'Images utilisées : {ids}',
  'idle': 'Inactif',
  'creatingSession': 'Création de la session',
  'connecting': 'Connexion en cours',
  'stopping': 'Arrêt en cours',
  'stopped': 'Arrêté',
  'connectionFailed': 'Échec de la connexion',
  'cameraNotConfigured': 'FastAPI n’est pas configuré. Ouvrez les paramètres et associez le téléphone au tableau de bord.',
  'connectionInterrupted':
      'Connexion interrompue. Nouvelle tentative de connexion…',
  'cameraPreview': 'Aperçu de la caméra en direct',
  'backendState': 'État du serveur : {state}',
  'sessionId': 'Identifiant de session : {id}',
  'liveKitRoom': 'Salle LiveKit : {room}',
  'questionSearching': 'Question reconnue. Recherche dans les images récentes…',
  'processingStatus': 'État : {status}',
  'assistiveLabel': 'Avertissement sur l’assistance',
  'languageAutoSelected': 'Détection automatique de la langue sélectionnée',
  'languageEnglishSelected': 'Langue de réponse anglaise sélectionnée',
  'languageFrenchSelected': 'Langue de réponse française sélectionnée',
  'questionProcessing': 'Traitement en cours',
  'questionAnswerReady':
      'Réponse prête. Touchez Écouter la réponse pour l’entendre.',
  'questionPlaying': 'Lecture de la réponse',
  'questionCompleted': 'Lecture de la réponse terminée',
  'questionFailed': 'Échec du traitement de la question',
  'questionCancelled': 'Question annulée',
  'questionRecorded': 'Enregistrement prêt à être envoyé',
  'noSession': 'Aucune session caméra active.',
  'session': 'Session : {id}',
  'previewDuringQuestion':
      'Aperçu de la caméra pendant le traitement de la question',
  'questionUploading': 'Envoi de la question',
  'questionRecording': 'Enregistrement en cours',
  'permissionDenied': 'Autorisation nécessaire',
};
