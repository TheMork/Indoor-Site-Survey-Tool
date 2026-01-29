import numpy as np
import pandas as pd
import matplotlib.pyplot as plt
from scipy.interpolate import griddata
from scipy.spatial import cKDTree
from PIL import Image

def generate_heatmap(data, background_image_path, value_column='rssi', resolution_scale=1.0, max_distance=100):
    """
    Generates a heatmap overlaying the background image.

    Args:
        data: DataFrame containing 'x', 'y', and value_column.
        background_image_path: Path to the floor plan image.
        value_column: The column to visualize (e.g., 'rssi', 'noise').
        resolution_scale: Scale factor for grid resolution (1.0 = 1 pixel per unit).
        max_distance: Maximum distance from a measured point to interpolate.
    """
    if data.empty:
        print("No data to plot.")
        return

    try:
        img = Image.open(background_image_path)
        img_width, img_height = img.size
    except Exception as e:
        print(f"Error loading image: {e}")
        return

    # Check if we have enough points for cubic interpolation (needs at least 4 usually, 3 for linear)
    points = data[['x', 'y']].values
    values = data[value_column].values

    if len(points) < 3:
        print("Not enough points to generate heatmap (need at least 3).")
        return

    # Create grid
    # x: 0 to width, y: 0 to height
    # using complex number in step allows specifying number of points, but here we want fixed resolution
    # so we use arange.
    xi = np.arange(0, img_width, 1/resolution_scale)
    yi = np.arange(0, img_height, 1/resolution_scale)
    grid_x, grid_y = np.meshgrid(xi, yi)

    # Interpolate
    try:
        # method='cubic' requires adequate points and distribution.
        method = 'cubic'
        if len(points) < 4:
            method = 'linear'

        grid_z = griddata(points, values, (grid_x, grid_y), method=method)
    except Exception as e:
        print(f"Interpolation error with {method}: {e}")
        # Fallback
        if method == 'cubic':
            try:
                grid_z = griddata(points, values, (grid_x, grid_y), method='linear')
            except Exception as e2:
                print(f"Fallback interpolation error: {e2}")
                return
        else:
            return

    # Clipping
    # Calculate distance from each grid point to nearest data point using KDTree for speed
    grid_points = np.vstack([grid_x.ravel(), grid_y.ravel()]).T
    tree = cKDTree(points)
    dists, _ = tree.query(grid_points)

    mask = dists.reshape(grid_z.shape) > max_distance
    grid_z[mask] = np.nan

    # Plot
    plt.figure(figsize=(10, 8))

    # Plot background image
    # origin='upper' puts (0,0) at top-left
    plt.imshow(img, extent=[0, img_width, img_height, 0], origin='upper')

    # Plot heatmap
    plt.imshow(grid_z, extent=[0, img_width, img_height, 0], alpha=0.6, cmap='jet', origin='upper')

    plt.colorbar(label=value_column.upper())
    plt.title(f"Heatmap: {value_column.upper()}")
    plt.xlabel("X (px)")
    plt.ylabel("Y (px)")

    # Add scatter plot of original points
    plt.scatter(data['x'], data['y'], c='black', s=20, marker='x', label='Measurement')
    plt.legend()

    plt.tight_layout()
    plt.show()
