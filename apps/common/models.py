import secrets

from django.db import models 


def generate_id (prefix=""):
    token =secrets.token_urlsafe(16)
    return f"{prefix}_{token}" if prefix else token 

class BaseModel(models.Model):
    id_prefix =""
    id =models.CharField(primary_key=True, max_length=50, editable=False)
    created_at = models.DateTimeField (auto_now_add=True)
    updated_at= models.DateTimeField (auto_now_add=True)

    class Meta:
        abstract = True
        ordering = ["-created_at"]

    def save (self, *args, **kwargs):
        if not self.id:
           self.id = generate_id(self.id_prefix)
        super().save(*args, **kwargs)

