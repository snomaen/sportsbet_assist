from invoke import task

@task
def run_tests(c):
    c.run("python -m unittest discover tests")

@task
def run_app(c):
    c.run("python src/main.py")

@task
def install_deps(c):
    c.run("pip install -r requirements.txt")

@task
def lint(c):
    c.run("python -m flake8 src tests")

@task
def format_code(c):
    c.run("python -m black src tests")

@task
def install_scheduler(c):
    c.run("bash deploy/systemd/install_scheduler.sh")
