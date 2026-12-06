"""
NetGuard — Gemini AI Proxy Views
Centralizes Gemini AI calls and handles fallback logic if API key is missing.
"""
from rest_framework.views import APIView
from rest_framework.response import Response
from rest_framework.permissions import AllowAny, IsAuthenticated
from django.conf import settings
import google.generativeai as genai
import json
import logging
import time

logger = logging.getLogger(__name__)


def get_gemini_model():
    """Initializes and returns a Gemini generative model if API key is configured."""
    key = getattr(settings, 'GEMINI_API_KEY', '')
    if not key:
        return None
    try:
        genai.configure(api_key=key)
        # Use Google's moving flash alias so the proxy follows current API availability.
        return genai.GenerativeModel('gemini-flash-latest')
    except Exception as e:
        logger.error(f"Failed to configure Gemini client: {e}")
        return None


class AutoDiagnoseProxyView(APIView):
    """
    POST /api/v1/ai/auto-diagnose/
    Proxies technician app auto-diagnosis to Gemini.
    """
    permission_classes = [AllowAny]

    def post(self, request):
        body = request.data
        ticket_id = body.get('ticketId', 'TKT-TEMP')
        fault_type = body.get('faultType', 'COUPURE_FIBRE')
        address = body.get('address', 'N/A')
        sector = body.get('sector', 'N/A')
        fiber_specs = body.get('fiberSpecs', {})
        otdr_data = body.get('otdrData', {})
        subscribers_impacted = body.get('subscribersImpacted', 0)

        model = get_gemini_model()
        diagnosis_result = None

        if model:
            prompt = f"""Vous êtes l'expert diagnostic réseau fibre optique FTTH/GPON du NOC Télécom.
Analysez l'incident suivant et générez un diagnostic technique complet :
- Ticket: {ticket_id}
- Type présumé: {fault_type}
- Secteur: {sector} ({address})
- NRO Origin: {fiber_specs.get('nroName', 'NRO-01')}, PBO: {fiber_specs.get('pboName', 'PBO-01')}
- Tube: {fiber_specs.get('tubeColor', 'Bleu')}, Fibre: {fiber_specs.get('fiberNumber', 'Rouge')}
- OLT/Slot: {fiber_specs.get('oltSlotPort', 'OLT-01/S1/P4')}
- Données Réflectomètre (OTDR):
  * Atténuation totale: {otdr_data.get('totalLossDb', 18.45)} dB
  * Distance de rupture estimée: {otdr_data.get('faultDistanceMeters', 852)} mètres
- Abonnés impactés: {subscribers_impacted}

Générez une réponse JSON strictement structurée avec l'explication précise de la panne, la certitude, les actions correctives recommandées pour le technicien terrain, le matériel requis et la référence de prise en charge NOC.
JSON keys required:
- causeTitle: string (French short title)
- causeCategory: string (French category)
- confidenceScore: number (confidence percentage 0-100)
- severity: string (CRITICAL, HIGH, MEDIUM, LOW)
- detailedExplanation: string (French detail)
- faultLocationText: string (French location)
- recommendedActions: string list (French steps)
- materialsRequired: string list (French tools)
- estimatedRepairMinutes: number
"""
            try:
                # Use JSON output constraint if supported, or standard generate text
                response = model.generate_content(
                    prompt,
                    generation_config={"response_mime_type": "application/json"}
                )
                diagnosis_result = json.loads(response.text.strip())
            except Exception as e:
                logger.error(f"Gemini API execution error: {e}")

        # Fallback rule-engine if Gemini fails/not configured
        if not diagnosis_result:
            is_cut = fault_type == 'BREAK' or fault_type == 'COUPURE_FIBRE'
            diagnosis_result = {
                "causeTitle": "Sectionnement physique de câble optique ADSS" if is_cut else "Macrocourbure / Contrainte mécanique au PBO",
                "causeCategory": "Rupture de Câble" if is_cut else "Affaiblissement Élevé",
                "confidenceScore": 94,
                "severity": "CRITICAL" if is_cut else "HIGH",
                "detailedExplanation": f"Analyse réflectométrique confirmant une rupture nette sur le brin {fiber_specs.get('fiberNumber', '4')} (Tube {fiber_specs.get('tubeColor', 'Bleu')}). Réflexion de Fresnel terminale détectée à {otdr_data.get('faultDistanceMeters', 850)}m.",
                "faultLocationText": f"À environ {otdr_data.get('faultDistanceMeters', 850)} mètres du central NRO ({fiber_specs.get('nroName', 'NRO-01')}).",
                "recommendedActions": [
                    "Sécuriser la zone d'intervention et baliser le véhicule d'atelier",
                    "Ouvrir la chambre de passage et vérifier l'état du boîtier de protection d'épissure (BPE)",
                    "Effectuer une préparation du tube et cliver la fibre avec cliveuse de précision",
                    "Réaliser une fusion arc électrique et poser un sleeve thermo-rétractable 45mm",
                    "Refaire une mesure de contrôle OTDR dans les deux fenêtres"
                ],
                "materialsRequired": [
                    "Sleeves de protection thermo 45mm",
                    "Cliveuse de précision + Dénudeuse 3 positions",
                    "Lingettes pré-imbibées d'alcool Isopropylique",
                    "Réflectomètre OTDR + Bobine d'amorce"
                ],
                "estimatedRepairMinutes": 45 if is_cut else 25
            }

        noc_ref = f"NOC-AUTO-{str(int(time.time()))[-6:]}"
        return Response({
            'success': True,
            'nocRef': noc_ref,
            'timestamp': timezone.now().isoformat() if 'timezone' in globals() else time.strftime('%Y-%m-%dT%H:%M:%SZ'),
            'ticketId': ticket_id,
            'diagnosis': diagnosis_result
        })


class AnalyzeIncidentProxyView(APIView):
    """
    POST /api/v1/ai/analyze-incident/
    Proxies NOC administrator incident analysis.
    """
    permission_classes = [AllowAny]

    def post(self, request):
        body = request.data
        title = body.get('title', '')
        description = body.get('description', '')
        category = body.get('category', '')
        optical_dbm = body.get('opticalDbm', -19.5)
        ping_ms = body.get('pingMs', 12.5)
        packet_loss = body.get('packetLoss', 0.0)
        affected_count = body.get('affectedCount', 1)
        pop_node_code = body.get('popNodeCode', 'POP-01')

        model = get_gemini_model()
        analysis = None

        if model:
            prompt = f"""You are a Principal Network Operations Center (NOC) Telecom Expert for an Internet Service Provider (ISP).
Analyze the following live incident telemetry data and provide a concise, expert diagnostic summary:

Incident Title: {title}
Description: {description}
Category: {category}
POP Node: {pop_node_code}
Optical RX Power: {optical_dbm} dBm (Normal range: -27 to -12 dBm)
Ping Latency: {ping_ms} ms
Packet Loss: {packet_loss}%
Affected Customers: {affected_count}

Respond in clean JSON format with these exact keys:
- rootCauseAnalysis: string (detailed technical diagnosis of what physical or logical layer failed)
- recommendedTechnicianSkills: string[] (array of 2-3 specific technician skill sets required)
- estimatedRepairMinutes: number (estimated time to resolve in minutes)
- customerBroadcastSuggestion: string (outage notification text to send to affected subscribers via SMS/WhatsApp in French)
"""
            try:
                response = model.generate_content(
                    prompt,
                    generation_config={"response_mime_type": "application/json"}
                )
                analysis = json.loads(response.text.strip())
            except Exception as e:
                logger.error(f"Gemini execution error: {e}")

        if not analysis:
            analysis = {
                "rootCauseAnalysis": f"Rule-based Analysis: Incident on {pop_node_code} with {affected_count} affected customers. Optical RX level at {optical_dbm} dBm indicates physical layer impairment or optical line loss.",
                "recommendedTechnicianSkills": ["Optical Fusion Splicing", "OTDR Line Testing"],
                "estimatedRepairMinutes": 60,
                "customerBroadcastSuggestion": f"Alerte NetPulse: Panne de secteur détectée sur {title}. Équipe technique en cours d'intervention. Rétablissement sous 1h."
            }

        return Response(analysis)


class DraftNotificationProxyView(APIView):
    """
    POST /api/v1/ai/draft-notification/
    Generates tailored French customer alerts via Gemini.
    """
    permission_classes = [AllowAny]

    def post(self, request):
        body = request.data
        incident_title = body.get('incidentTitle', '')
        incident_number = body.get('incidentNumber', '')
        stage = body.get('stage', '')
        region = body.get('region', '')
        eta_minutes = body.get('etaMinutes', 45)
        channel = body.get('channel', 'SMS')

        model = get_gemini_model()
        draft = None

        if model:
            prompt = f"""Rédige un message de notification clair, professionnel et rassurant en Français destiné aux abonnés d'un Fournisseur d'Accès Internet (FAI) suite à un incident réseau.

Numéro d'incident : {incident_number}
Titre de l'incident : {incident_title}
Statut actuel : {stage}
Région/Secteur : {region}
Canal de diffusion : {channel}
Temps estimé de rétablissement (ETR) : {eta_minutes} minutes

Consignes :
- Si SMS : très concis (< 160 caractères), poli et direct.
- Si WhatsApp/Email : informatif, expliquant qu'une équipe technique est sur le terrain, avec temps estimé et consignes si nécessaire.
- Inclure une mention du FAI et un lien fictif de suivi (https://fai-status.cm/suivi).
- Répondre uniquement avec le texte brut du message sans guillemets.
"""
            try:
                response = model.generate_content(prompt)
                draft = response.text.strip()
            except Exception as e:
                logger.error(f"Gemini execution error: {e}")

        if not draft:
            draft = f"Mise à jour NetPulse [{incident_number}]: Nos équipes résolvent actuellement un incident à {region}. Rétablissement estimé sous {eta_minutes} min. Suivi: https://fai-status.cm/suivi"

        return Response({"draft": draft})


class ParseFieldReportProxyView(APIView):
    """
    POST /api/v1/ai/parse-field-report/
    Extracts structured notes and status coordinates from unstructured chat text.
    """
    permission_classes = [AllowAny]

    def post(self, request):
        body = request.data
        text_report = body.get('textReport', '')
        incident_number = body.get('incidentNumber', 'INC-TEMP')

        model = get_gemini_model()
        parsed = None

        if model:
            prompt = f"""Tu es un Expert Supérieur Supervision Télécom & Réseau FAI (NOC).
Extrais les informations structurées de cette conversation terrain WhatsApp/SMS:
--- RAPPORT TERRAIN ---
{text_report}
-----------------------

Réponds obligatoirement en format JSON avec ces clés exactes :
- extractedStage: string de type ['NO_SIGNAL_DETECTED', 'POSSIBLE_ISSUE_DETECTED', 'DIAGNOSTIC_RECEIVED', 'INCIDENT_CONFIRMED', 'TECHNICIAN_ASSIGNED', 'INTERVENTION_IN_PROGRESS', 'RESOLVED']
- stageLabelFr: string (ex: "Soudure de fibre en cours", "Signal optique rétabli")
- technicianName: string
- etaMinutes: number
- summaryNotes: string
- rootCauseUpdate: string
- otdrDistanceMeters: number or null
- aiConfidence: number (0.0 to 1.0)
- suggestedBroadcastMessage: string
- recommendedNocAction: string
"""
            try:
                response = model.generate_content(
                    prompt,
                    generation_config={"response_mime_type": "application/json"}
                )
                parsed = json.loads(response.text.strip())
            except Exception as e:
                logger.error(f"Gemini execution error: {e}")

        if not parsed:
            lower_text = text_report.lower()
            stage = 'INTERVENTION_IN_PROGRESS'
            label = 'Intervention en Cours'
            eta = 35

            if 'résolu' in lower_text or 'soudure terminée' in lower_text or 'signal rétabli' in lower_text:
                stage = 'RESOLVED'
                label = 'Incident Résolu - Ligne Rétablie'
                eta = 0

            parsed = {
                "extractedStage": stage,
                "stageLabelFr": label,
                "technicianName": "Équipe terrain",
                "etaMinutes": eta,
                "summaryNotes": f"Notes : {text_report[:100]}...",
                "rootCauseUpdate": "Sectionnement optique identifié.",
                "otdrDistanceMeters": 850,
                "aiConfidence": 0.85,
                "suggestedBroadcastMessage": f"Mise à jour FAI [{incident_number}]: Les équipes réparent activement la ligne fibre. ETR estimé: {eta} min.",
                "recommendedNocAction": "Mettre à jour le statut dans la console et informer le NOC principal."
            }

        return Response(parsed)


class IncidentFollowUpAssistantView(APIView):
    """
    Ask Gemini to summarize an external update and propose a factual next
    question for the admin. Gemini never changes incident state or claims
    resolution without an explicit confirmed update.
    """
    permission_classes = [IsAuthenticated]

    def post(self, request):
        incident_id = str(request.data.get('incidentId') or '').strip()
        channel = str(request.data.get('channel') or 'OTHER').upper()
        raw_update = str(request.data.get('rawUpdate') or '').strip()
        if not incident_id or not raw_update:
            return Response(
                {'error': 'incidentId and rawUpdate are required'},
                status=status.HTTP_400_BAD_REQUEST,
            )

        from apps.incidents.models import Incident
        try:
            incident = Incident.objects.select_related('pop_node').get(id=incident_id)
        except Incident.DoesNotExist:
            return Response({'error': 'Incident not found'}, status=status.HTTP_404_NOT_FOUND)

        model = get_gemini_model()
        result = None
        if model:
            prompt = f"""Tu es l'assistant du NOC NetGuard. Analyse uniquement les faits fournis.
Incident: {incident.incident_number} - {incident.title}
Statut actuel: {incident.stage}
Canal source: {channel}
Mise à jour reçue: {raw_update}

Réponds en JSON avec:
- summary: résumé factuel en français
- questionToAdmin: question courte demandant confirmation ou mise à jour manquante
- confidence: nombre de 0 à 1
- likelyStage: NO_SIGNAL_DETECTED, POSSIBLE_ISSUE_DETECTED, DIAGNOSTIC_RECEIVED, INCIDENT_CONFIRMED, TECHNICIAN_ASSIGNED, INTERVENTION_IN_PROGRESS, RESOLVED ou UNKNOWN
- needsAdminConfirmation: boolean
- noUnsupportedClaim: boolean
Ne déduis pas une panne résolue sans mention explicite du rétablissement.
"""
            try:
                response = model.generate_content(
                    prompt,
                    generation_config={'response_mime_type': 'application/json'},
                )
                result = json.loads(response.text.strip())
            except Exception as exc:
                logger.error('Gemini incident follow-up failed: %s', exc)

        if not result:
            lower = raw_update.lower()
            resolved = any(token in lower for token in ('résolu', 'retabli', 'rétabli', 'rétabli', 'remis'))
            result = {
                'summary': raw_update[:500],
                'questionToAdmin': (
                    'Confirmez-vous explicitement que le signal a été rétabli pour tous les abonnés concernés ?'
                    if resolved else
                    'Avez-vous reçu une confirmation sur le statut actuel de l’abonné ou du secteur depuis cette mise à jour ?'
                ),
                'confidence': 0.55,
                'likelyStage': 'RESOLVED' if resolved else 'INTERVENTION_IN_PROGRESS',
                'needsAdminConfirmation': True,
                'noUnsupportedClaim': True,
            }

        return Response({
            'incidentId': str(incident.id),
            'incidentNumber': incident.incident_number,
            'analysis': result,
        })
