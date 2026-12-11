from getpass import GetPassWarning, getpass
import warnings
from django.contrib.auth import get_user_model
from django.contrib.auth.password_validation import validate_password
from django.core.exceptions import ValidationError
from django.core.management.base import BaseCommand, CommandError
from django.db import transaction


class Command(BaseCommand):
    help = '交互式初始化共用普通账号；已存在时不修改密码。'

    def handle(self, *args, **options):
        User = get_user_model()
        try:
            username = User.normalize_username(input('共用账号名：').strip())
            if not username:
                raise CommandError('账号名不能为空。')
            if User.objects.filter(username=username).exists():
                self.stdout.write('账号已存在，未修改账号或密码。')
                return
            account = User(username=username, is_staff=False, is_superuser=False)
            account.full_clean(exclude=['password'])
            with warnings.catch_warnings():
                warnings.simplefilter('error', GetPassWarning)
                password = getpass('密码（隐藏输入）：')
                confirmation = getpass('再次输入密码：')
            if password != confirmation:
                raise CommandError('两次密码不一致，未创建账号。')
            validate_password(password, account)
            account.set_password(password)
            with transaction.atomic():
                if User.objects.filter(username=username).exists():
                    self.stdout.write('账号已存在，未修改账号或密码。')
                    return
                account.save()
        except GetPassWarning:
            raise CommandError('当前终端不能隐藏密码输入，请在交互式终端重试；未创建账号。') from None
        except (EOFError, KeyboardInterrupt):
            raise CommandError('初始化已取消，未创建账号。') from None
        except ValidationError as exc:
            raise CommandError('；'.join(exc.messages)) from None
        self.stdout.write(self.style.SUCCESS('共用普通账号已创建。'))
