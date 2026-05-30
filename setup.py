from setuptools import setup, find_packages

setup(
    name="lac-lock",
    version="1.0.0",
    author="Foxheeio",
    author_email="foxheeio@users.noreply.github.com",
    description="A serverless POSIX-compliant local-first concurrency lock with avoidance caching for multi-agent systems.",
    long_description=open("README.md", encoding="utf-8").read(),
    long_description_content_type="text/markdown",
    url="https://github.com/foxheeio/lac-protocol",
    packages=find_packages(),
    classifiers=[
        "Programming Language :: Python :: 3",
        "License :: OSI Approved :: MIT License",
        "Operating System :: OS Independent",
    ],
    python_requires=">=3.7",
)
