from flask import Blueprint

core_bp = Blueprint('core', __name__)

from app.blueprints.core.controllers import auth  
from app.blueprints.core.controllers import bitacora  
from app.blueprints.core.controllers import divulgacion  
from app.blueprints.core.controllers import roles  
from app.blueprints.core.controllers import usuarios  
from app.blueprints.core.controllers import ayuda  