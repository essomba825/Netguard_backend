from django.core.management.base import BaseCommand, CommandError
from django.db import transaction

from apps.communications.models import GatewayDevice


class Command(BaseCommand):
    help = 'Create or rotate an SMS gateway token from a trusted server shell.'

    def add_arguments(self, parser):
        parser.add_argument('--name')
        parser.add_argument('--device-id')
        parser.add_argument('--phone-number')
        parser.add_argument('--rotate-token', action='store_true')
        parser.add_argument(
            '--deactivate-others',
            action='store_true',
            help='Deactivate every other gateway device after provisioning.',
        )
        parser.add_argument(
            '--list',
            action='store_true',
            dest='list_devices',
            help='List gateway IDs and status without displaying any tokens.',
        )

    def handle(self, *args, **options):
        if options['list_devices']:
            if any(options[key] for key in ('name', 'device_id', 'phone_number', 'rotate_token', 'deactivate_others')):
                raise CommandError('--list cannot be combined with provisioning options.')
            self.list_devices()
            return

        name = (options['name'] or '').strip()
        device_id = options['device_id']
        if bool(name) == bool(device_id):
            raise CommandError('Provide exactly one of --name or --device-id.')
        if device_id and not options['rotate_token']:
            raise CommandError('--device-id requires --rotate-token.')

        device = self.find_device(name, device_id, options['rotate_token'])
        token = GatewayDevice.generate_token()
        is_new = device is None

        with transaction.atomic():
            if is_new:
                device = GatewayDevice(
                    name=name,
                    phone_number=options['phone_number'] or '',
                    api_token=token,
                    is_active=True,
                )
                device.save()
            else:
                device.api_token = token
                device.is_active = True
                if options['phone_number'] is not None:
                    device.phone_number = options['phone_number']
                device.save(update_fields=['api_token', 'is_active', 'phone_number', 'updated_at'])

            deactivated_count = 0
            if options['deactivate_others']:
                deactivated_count = GatewayDevice.objects.exclude(pk=device.pk).filter(
                    is_active=True
                ).update(is_active=False)

        action = 'Created' if is_new else 'Rotated'
        self.stdout.write(self.style.SUCCESS(
            f'{action} gateway "{device.name}" (id={device.pk}, active={device.is_active}).'
        ))
        if deactivated_count:
            self.stdout.write(f'Deactivated other active gateways: {deactivated_count}.')
        self.stdout.write('Gateway token (copy once into the app settings):')
        self.stdout.write(token)
        self.stdout.write('Do not paste this token into chat, source control, or deployment logs.')

    def find_device(self, name, device_id, rotate_token):
        if device_id:
            try:
                return GatewayDevice.objects.get(pk=device_id)
            except GatewayDevice.DoesNotExist as exc:
                raise CommandError(f'No gateway device found with id {device_id}.') from exc

        matches = list(GatewayDevice.objects.filter(name=name).order_by('-created_at'))
        if len(matches) > 1:
            raise CommandError(
                f'Multiple gateways named "{name}" exist. Use --device-id with --rotate-token.'
            )
        if matches and not rotate_token:
            raise CommandError(
                f'Gateway "{name}" already exists. Add --rotate-token to rotate its token.'
            )
        if not matches and rotate_token:
            raise CommandError(
                f'Gateway "{name}" does not exist. Omit --rotate-token to create it.'
            )
        return matches[0] if matches else None

    def list_devices(self):
        devices = GatewayDevice.objects.order_by('-created_at')
        if not devices.exists():
            self.stdout.write('No gateway devices are registered.')
            return

        for device in devices:
            self.stdout.write(
                f'{device.pk}\t{device.name}\tactive={device.is_active}\t'
                f'last_seen_at={device.last_seen_at or "never"}'
            )
