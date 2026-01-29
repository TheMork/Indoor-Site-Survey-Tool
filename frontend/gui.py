import sys
import os
import pandas as pd
import numpy as np
from datetime import datetime
from PyQt6.QtWidgets import (QApplication, QMainWindow, QFileDialog, QGraphicsView,
                             QGraphicsScene, QGraphicsPixmapItem, QVBoxLayout,
                             QHBoxLayout, QPushButton, QWidget, QLabel, QProgressDialog, QMessageBox, QInputDialog)
from PyQt6.QtGui import QPixmap, QColor, QBrush, QPen, QAction, QPainter
from PyQt6.QtCore import Qt, QThread, pyqtSignal, QPointF

from backend.scanner import Scanner
from analysis.heatmap import generate_heatmap

class ScannerWorker(QThread):
    scan_finished = pyqtSignal(dict) # Returns dictionary with results

    def __init__(self, interface='wlan0', dummy_mode=False):
        super().__init__()
        self.interface = interface
        self.dummy_mode = dummy_mode
        self.scanner = Scanner(interface=interface, dummy_mode=dummy_mode)
        self.x = 0
        self.y = 0

    def set_coordinates(self, x, y):
        self.x = x
        self.y = y

    def run(self):
        # Run scans
        # Wifi
        wifi_data = self.scanner.scan_wifi()
        # Spectrum
        noise = self.scanner.scan_spectrum()

        timestamp = datetime.now()

        results = {
            'timestamp': timestamp,
            'x': self.x,
            'y': self.y,
            'networks': wifi_data,
            'noise': noise
        }
        self.scan_finished.emit(results)


class ClickableGraphicsScene(QGraphicsScene):
    clicked = pyqtSignal(float, float)

    def mousePressEvent(self, event):
        # Map scene coordinates
        pos = event.scenePos()
        self.clicked.emit(pos.x(), pos.y())
        super().mousePressEvent(event)


class MainWindow(QMainWindow):
    def __init__(self):
        super().__init__()
        self.setWindowTitle("Indoor Site Survey Tool")
        self.resize(1000, 800)

        self.map_path = None
        self.data = [] # List of dicts (flat structure for CSV export)
        self.scan_in_progress = False

        # Init UI
        self.init_ui()

        # Init Worker
        # Auto-detect dummy mode handled by Scanner, but passing False lets Scanner decide.
        self.worker = ScannerWorker(dummy_mode=False)
        self.worker.scan_finished.connect(self.on_scan_finished)

    def init_ui(self):
        # Main Widget
        central_widget = QWidget()
        self.setCentralWidget(central_widget)
        layout = QVBoxLayout(central_widget)

        # Toolbar
        toolbar_layout = QHBoxLayout()

        self.btn_load_map = QPushButton("Load Map")
        self.btn_load_map.clicked.connect(self.load_map)
        toolbar_layout.addWidget(self.btn_load_map)

        self.btn_save_csv = QPushButton("Save CSV")
        self.btn_save_csv.clicked.connect(self.save_csv)
        self.btn_save_csv.setEnabled(False)
        toolbar_layout.addWidget(self.btn_save_csv)

        self.btn_heatmap_rssi = QPushButton("Show Heatmap (RSSI)")
        self.btn_heatmap_rssi.clicked.connect(lambda: self.show_heatmap('rssi'))
        self.btn_heatmap_rssi.setEnabled(False)
        toolbar_layout.addWidget(self.btn_heatmap_rssi)

        self.btn_heatmap_noise = QPushButton("Show Heatmap (Noise)")
        self.btn_heatmap_noise.clicked.connect(lambda: self.show_heatmap('noise'))
        self.btn_heatmap_noise.setEnabled(False)
        toolbar_layout.addWidget(self.btn_heatmap_noise)

        self.status_label = QLabel("Ready")
        toolbar_layout.addWidget(self.status_label)

        toolbar_layout.addStretch()
        layout.addLayout(toolbar_layout)

        # Map View
        self.scene = ClickableGraphicsScene()
        self.scene.clicked.connect(self.on_map_clicked)

        self.view = QGraphicsView(self.scene)
        self.view.setRenderHint(QPainter.RenderHint.Antialiasing)
        self.view.setDragMode(QGraphicsView.DragMode.ScrollHandDrag)
        layout.addWidget(self.view)

    def load_map(self):
        file_name, _ = QFileDialog.getOpenFileName(self, "Open Map Image", "", "Images (*.png *.jpg *.jpeg *.bmp)")
        if file_name:
            self.map_path = file_name
            pixmap = QPixmap(file_name)
            self.scene.clear()
            self.scene.addPixmap(pixmap)
            self.scene.setSceneRect(0, 0, pixmap.width(), pixmap.height())
            self.status_label.setText(f"Map loaded: {os.path.basename(file_name)}")

    def on_map_clicked(self, x, y):
        if self.map_path is None:
            QMessageBox.warning(self, "Warning", "Please load a map first.")
            return

        if self.scan_in_progress:
            return

        # Draw red dot immediately
        radius = 5
        self.scene.addEllipse(x - radius, y - radius, radius*2, radius*2,
                              QPen(Qt.GlobalColor.red), QBrush(Qt.GlobalColor.red))

        # Start Scan
        self.scan_in_progress = True
        self.status_label.setText("Scanning...")
        self.worker.set_coordinates(x, y)
        self.worker.start()

    def on_scan_finished(self, results):
        self.scan_in_progress = False
        self.status_label.setText("Scan Complete")

        timestamp = results['timestamp']
        x = results['x']
        y = results['y']
        noise = results['noise']
        networks = results['networks']

        count = 0
        for net in networks:
            row = {
                'timestamp': timestamp,
                'x': x,
                'y': y,
                'ssid': net.get('ssid', ''),
                'bssid': net.get('bssid', ''),
                'rssi': net.get('rssi', -100),
                'noise': noise
            }
            self.data.append(row)
            count += 1

        # If no networks, store just noise
        if count == 0:
             row = {
                'timestamp': timestamp,
                'x': x,
                'y': y,
                'ssid': '',
                'bssid': '',
                'rssi': np.nan,
                'noise': noise
            }
             self.data.append(row)

        if self.data:
            self.btn_save_csv.setEnabled(True)
            self.btn_heatmap_rssi.setEnabled(True)
            self.btn_heatmap_noise.setEnabled(True)

    def save_csv(self):
        if not self.data:
            return

        file_name, _ = QFileDialog.getSaveFileName(self, "Save CSV", "", "CSV Files (*.csv)")
        if file_name:
            df = pd.DataFrame(self.data)
            df.to_csv(file_name, index=False)
            self.status_label.setText(f"Saved {len(self.data)} records to {os.path.basename(file_name)}")

    def show_heatmap(self, mode='rssi'):
        if not self.data or not self.map_path:
            return

        df = pd.DataFrame(self.data)

        filtered_df = df.copy()

        if mode == 'rssi':
            # Ask user for specific SSID if available
            unique_ssids = filtered_df['ssid'].unique()
            unique_ssids = [s for s in unique_ssids if s] # filter empty

            if len(unique_ssids) > 0:
                ssid, ok = QInputDialog.getItem(self, "Select SSID", "Choose SSID to map:", ["(All - Max Signal)"] + list(unique_ssids), 0, False)
                if ok and ssid:
                    if ssid != "(All - Max Signal)":
                         filtered_df = filtered_df[filtered_df['ssid'] == ssid]

            # Group by x, y and take max RSSI
            filtered_df = filtered_df.groupby(['x', 'y'], as_index=False)['rssi'].max()
            col = 'rssi'
        else:
            # Noise
            # Group by x, y and take mean noise
            filtered_df = filtered_df.groupby(['x', 'y'], as_index=False)['noise'].mean()
            col = 'noise'

        generate_heatmap(filtered_df, self.map_path, value_column=col)
