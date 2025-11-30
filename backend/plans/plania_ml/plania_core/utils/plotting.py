# En plania_core/utils/plotting.py
from matplotlib import colors, cm
import matplotlib.pyplot as plt
from matplotlib import colors, cm
import matplotlib.path as mplp
import numpy as np
import torch
from skimage import draw
from shapely.geometry import Polygon, Point
from matplotlib import colors ,colormaps 

import matplotlib.pyplot as plt
def discrete_cmap():
    """create a colormap with N (N<15) discrete colors and register it"""
    # define individual colors as hex values
    cpool = ['#DCDCDC', '#b3de69', '#000000', '#8dd3c7', '#fdb462',
             '#fccde5', '#80b1d3', '#808080', '#fb8072', '#696969',
             '#577a4d', '#ffffb3']
    cmap3 = colors.ListedColormap(cpool, 'rooms')
    colormaps.register_cmap(cmap=cmap3)

    cpool = ['#DCDCDC', '#8dd3c7', '#b15928', '#fdb462', '#ffff99',
             '#fccde5', '#80b1d3', '#808080', '#fb8072', '#696969',
             '#577a4d']
    cmap3 = colors.ListedColormap(cpool, 'icons')
    colormaps.register_cmap(cmap=cmap3)

    """create a colormap with N (N<15) discrete colors and register it"""
    # define individual colors as hex values
    cpool = ['#DCDCDC', '#b3de69', '#000000', '#8dd3c7', '#fdb462',
             '#fccde5', '#80b1d3', '#808080', '#fb8072', '#696969',
             '#577a4d', '#ffffb3', 'd3d5d7']
    cmap3 = colors.ListedColormap(cpool, 'rooms_furu')
    colormaps.register_cmap(cmap=cmap3)

    cpool = ['#DCDCDC', '#8dd3c7', '#b15928', '#fdb462', '#ffff99',
             '#fccde5', '#80b1d3', '#808080', '#fb8072', '#696969',
             '#577a4d']
    cmap3 = colors.ListedColormap(cpool, 'rooms_furu')
    colormaps.register_cmap(cmap=cmap3)
    

def register_custom_cmaps(room_classes_map, icon_classes_map):
    # Lógica para crear un colormap a partir de tus clases
    # ROOMS
    cpool_rooms = ['#DCDCDC', '#8dd3c7', '#b15928', '#fdb462', '#ff7f00', '#1f77b4', '#2ca02c', '#d62728', '#9467bd', '#8c564b', 
 '#e377c2', '#7f7f7f', '#bcbd22', '#17becf', '#c6dbef', '#636363', '#e5ba92', '#e8c8a1', '#c6dbef', '#9d9d9d', 
 '#5a5a5a', '#f0e6a4', '#f5bcbd', '#e6f5e6', '#4e92d3', '#f0c6b3', '#53a2b3', '#fda46d', '#78c0e0', '#d9b3e6']
 # Define tus colores
    cmap_rooms = colors.ListedColormap(cpool_rooms[:len(room_classes_map)], 'rooms')
    try:
        colormaps.register(cmap=cmap_rooms)
    except ValueError:
        # Esto evita un error si ejecutas el script múltiples veces en la misma sesión
        print("Advertencia: El colormap 'rooms' ya está registrado. Se sobreescribirá.")
        colormaps.register(cmap=cmap_rooms, force=True)
    # ICONS
    cpool_icons = ['#ed8b96', '#a9e8e0', '#b3d9f4', '#b5b4a9', '#f5f1f1', '#ffb84d', '#f7cfc2', '#84c2d0', '#6bcce9', '#f1d9c6', 
 '#e6b8b9', '#83b5a0', '#a3c1d3', '#ff9d8d', '#ffcf5f', '#d1e2c6', '#4b80b9', '#c9dbeb', '#b9c5a8', '#9e9b6b', 
 '#f5cd90', '#96b7b2', '#fb746c', '#80a5af', '#ffdab9', '#c7c9d6', '#c0e2e6', '#cb87d1', '#9fdfd0', '#bc91be']

    cmap_icons = colors.ListedColormap(cpool_icons[:len(icon_classes_map)], 'icons')
    try:
        colormaps.register(cmap=cmap_icons)
    except ValueError:
        print("Advertencia: El colormap 'icons' ya está registrado. Se sobreescribirá.")
        colormaps.register(cmap=cmap_icons, force=True)