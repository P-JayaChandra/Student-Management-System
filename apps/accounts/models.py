from django.contrib.auth.models import AbstractUser
from django.db import models
class User(AbstractUser):
    class Role(models.TextChoices):
        SUPERADMIN="SUPERADMIN","Super Administrator"
        ADMIN="ADMIN","College Administrator"
        FACULTY="FACULTY","Faculty"
        STUDENT="STUDENT","Student"
        PARENT="PARENT","Parent"
    role=models.CharField(max_length=20,choices=Role.choices,default=Role.STUDENT,db_index=True)
    phone=models.CharField(max_length=20,blank=True)
    def is_staff_role(self):
        return self.role in {self.Role.SUPERADMIN,self.Role.ADMIN,self.Role.FACULTY}
