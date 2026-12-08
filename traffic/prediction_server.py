"""Standalone member-four demo; does not import the medical engine or sync scheduler."""
from flask import Flask
from traffic.prediction_api import create_prediction_blueprint


def create_app():
    app = Flask(__name__)
    app.config['MAX_CONTENT_LENGTH'] = 16 * 1024
    app.register_blueprint(create_prediction_blueprint())
    return app


if __name__ == '__main__':
    create_app().run(host='127.0.0.1', port=5002, debug=False)
